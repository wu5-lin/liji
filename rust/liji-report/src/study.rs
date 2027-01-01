//! The unit of replication is an explicitly identified specimen, never an image.
use crate::material::{stats, Stats};
use serde::Serialize;
use statrs::distribution::{ContinuousCDF, Normal, StudentsT};
use std::collections::BTreeMap;

pub type Input = (String, String, Vec<f64>);
#[derive(Serialize)]
pub struct Specimen {
    pub id: String,
    pub fields: Vec<usize>,
    pub particles: Option<Stats>,
}
#[derive(Serialize)]
pub struct Fit {
    pub location: f64,
    pub sigma: f64,
    pub aic: f64,
    pub ks_distance: f64,
}
impl Fit {
    pub fn cdf(&self, x: f64, log: bool) -> f64 {
        if log && x <= 0. {
            return 0.;
        }
        Normal::new(self.location, self.sigma)
            .unwrap()
            .cdf(if log { x.ln() } else { x })
    }
}
#[derive(Serialize)]
pub struct Study {
    pub group: String,
    pub specimens: Vec<Specimen>,
    pub unassigned_fields: usize,
    pub pooled: Option<Stats>,
    pub specimen_means: Option<Stats>,
    pub se: Option<f64>,
    pub ci95: Option<[f64; 2]>,
    pub normal: Option<Fit>,
    pub lognormal: Option<Fit>,
    #[serde(skip)]
    pub ordered: Vec<f64>,
}
fn fit(xs: &[f64], log: bool) -> Option<Fit> {
    if xs.len() < 3 || xs.first() == xs.last() {
        return None;
    }
    let z = |x: f64| if log { x.ln() } else { x };
    let n = xs.len() as f64;
    let mu = xs.iter().map(|&x| z(x)).sum::<f64>() / n;
    let sigma = (xs.iter().map(|&x| (z(x) - mu).powi(2)).sum::<f64>() / n).sqrt();
    if sigma <= 0. || !sigma.is_finite() {
        return None;
    }
    // Include the Jacobian so both likelihoods refer to diameters in µm.
    let aic = 4.
        + n * (1. + std::f64::consts::TAU.ln() + 2. * sigma.ln() + if log { 2. * mu } else { 0. });
    let model = Normal::new(mu, sigma).ok()?;
    let mut d = 0_f64;
    for (i, &x) in xs.iter().enumerate() {
        let p = model.cdf(z(x));
        let k = i as f64;
        d = d.max(p - k / n).max((k + 1.) / n - p);
    }
    Some(Fit {
        location: mu,
        sigma,
        aic,
        ks_distance: d,
    })
}
pub fn studies(inputs: &[Input]) -> Vec<Study> {
    let mut groups = BTreeMap::new();
    for (index, (group, id, values)) in inputs.iter().enumerate() {
        groups
            .entry(group)
            .or_insert_with(Vec::new)
            .push((index + 1, id, values));
    }
    groups
        .into_iter()
        .map(|(group, fields)| {
            let mut ordered = vec![];
            let mut units: BTreeMap<String, (Vec<usize>, Vec<f64>)> = BTreeMap::new();
            let mut unassigned_fields = 0;
            for (index, id, ds) in fields {
                ordered.extend_from_slice(ds);
                if id.is_empty() {
                    unassigned_fields += 1;
                    continue;
                }
                let entry = units.entry(id.clone()).or_default();
                entry.0.push(index);
                entry.1.extend_from_slice(ds);
            }
            ordered.sort_unstable_by(f64::total_cmp);
            let specimens: Vec<_> = units
                .into_iter()
                .map(|(id, (fields, ds))| Specimen {
                    id,
                    fields,
                    particles: stats(&ds),
                })
                .collect();
            let means: Vec<_> = specimens
                .iter()
                .filter_map(|s| s.particles.as_ref().map(|p| p.mean))
                .collect();
            let specimen_means = if unassigned_fields == 0 && means.len() == specimens.len() {
                stats(&means)
            } else {
                None
            };
            let se = specimen_means
                .as_ref()
                .and_then(|s| s.sd.map(|sd| sd / (s.n as f64).sqrt()));
            let ci95 = se.and_then(|se| {
                let s = specimen_means.as_ref()?;
                let half = StudentsT::new(0., 1., (s.n - 1) as f64)
                    .ok()?
                    .inverse_cdf(0.975)
                    * se;
                half.is_finite().then_some([s.mean - half, s.mean + half])
            });
            Study {
                group: group.clone(),
                specimens,
                unassigned_fields,
                pooled: stats(&ordered),
                specimen_means,
                se,
                ci95,
                normal: fit(&ordered, false),
                lognormal: fit(&ordered, true),
                ordered,
            }
        })
        .collect()
}
#[cfg(test)]
mod tests {
    use super::*;
    fn field(id: &str, x: &[f64]) -> Input {
        ("G".into(), id.into(), x.to_vec())
    }
    #[test]
    fn equal_weight_and_t_interval() {
        let d = studies(&[
            field("A", &[1., 1.]),
            field("A", &[1.]),
            field("B", &[2.]),
            field("C", &[3.]),
        ]);
        let g = &d[0];
        assert_eq!(g.pooled.as_ref().unwrap().mean, 1.6);
        assert_eq!(g.specimens[0].fields, [1, 2]);
        assert_eq!(g.specimen_means.as_ref().unwrap().mean, 2.);
        let [lo, hi] = g.ci95.unwrap();
        assert!((hi - 4.48413771172).abs() < 1e-8);
        assert!((lo + hi - 4.).abs() < 1e-12);
    }
    #[test]
    fn incomplete_design_is_not_replication() {
        for id in ["", "A", "B"] {
            let d = studies(&[
                field("A", &[1.]),
                field("A", &[1.]),
                field(id, if id == "B" { &[] } else { &[1.] }),
            ]);
            assert!(d[0].ci95.is_none() && d[0].normal.is_none() && d[0].lognormal.is_none());
        }
    }
    #[test]
    fn fit_preserves_likelihood_difference_across_units() {
        let tests = |k: f64| studies(&[field("", &[k, k, 2. * k, 4. * k])]);
        let a = tests(1.);
        let b = tests(1000.);
        let diff = |x: &Study| x.normal.as_ref().unwrap().aic - x.lognormal.as_ref().unwrap().aic;
        assert!((diff(&a[0]) - diff(&b[0])).abs() < 1e-10);
        assert!(a[0].lognormal.as_ref().unwrap().ks_distance >= 0.25);
    }

    #[test]
    fn scipy_reference_with_ties() {
        let data = studies(&[field("A", &[1., 1., 2., 4.])]);
        let a = data[0].normal.as_ref().unwrap();
        let b = data[0].lognormal.as_ref().unwrap();
        assert!((a.aic - 16.97336869807004).abs() < 1e-10);
        assert!((b.aic - 15.079514186578095).abs() < 1e-10);
        assert!((a.ks_distance - 0.2928919108787374).abs() < 1e-9);
        assert!((b.ks_distance - 0.3171438518592434).abs() < 1e-9);
    }
    #[test]
    fn two_specimens_use_one_degree_of_freedom() {
        let data = studies(&[field("A", &[1.]), field("B", &[3.])]);
        let ci = data[0].ci95.unwrap();
        assert!((ci[1] - 14.7062047364).abs() < 1e-7);
    }
}
