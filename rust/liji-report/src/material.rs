//! Per-field descriptive statistics. Only confirmed independent repeats enter u_A.
use serde::Serialize;
#[derive(Serialize, Debug)]
pub struct Stats {
    pub n: usize,
    pub mean: f64,
    pub sd: Option<f64>,
    pub min: f64,
    pub max: f64,
    pub d10_d50_d90: [f64; 3],
}
pub fn stats(xs: &[f64]) -> Option<Stats> {
    if xs.is_empty() || xs.iter().any(|x| !x.is_finite() || *x <= 0.) {
        return None;
    }
    let mut a = xs.to_vec();
    a.sort_unstable_by(f64::total_cmp);
    let n = a.len();
    let mean = a.iter().sum::<f64>() / n as f64;
    let sd = (n > 1)
        .then(|| (a.iter().map(|x| (x - mean).powi(2)).sum::<f64>() / (n - 1) as f64).sqrt());
    if !mean.is_finite() || sd.is_some_and(|v| !v.is_finite()) {
        return None;
    }
    let qs = [0.1, 0.5, 0.9].map(|p| {
        let t = (n - 1) as f64 * p;
        let x = a[t as usize];
        x + (a[t.ceil() as usize] - x) * t.fract()
    });
    Some(Stats {
        n,
        mean,
        sd,
        min: a[0],
        max: a[n - 1],
        d10_d50_d90: qs,
    })
}
#[derive(Serialize, Debug)]
pub struct Budget {
    pub u_repeat: f64,
    pub u_calibration: f64,
    pub u_other: f64,
    pub combined: f64,
    pub k: f64,
    pub expanded: f64,
}
impl Stats {
    pub fn uncertainty(&self, relative_percent: f64, other: f64, k: f64) -> Option<Budget> {
        if !(relative_percent >= 0. && other >= 0. && k > 0. && k.is_finite()) {
            return None;
        }
        let u_repeat = self.sd? / (self.n as f64).sqrt();
        let u_calibration = self.mean * (relative_percent / 100.);
        let combined = u_repeat.hypot(u_calibration).hypot(other);
        let expanded = combined * k;
        expanded.is_finite().then_some(Budget {
            u_repeat,
            u_calibration,
            u_other: other,
            combined,
            k,
            expanded,
        })
    }
}
#[derive(Serialize, Debug)]
pub struct Intercepts {
    pub lines: usize,
    pub total_length: f64,
    pub crossings: usize,
    pub mean: Option<f64>,
}
pub fn intercepts(lines: &[(f64, usize)]) -> Option<Intercepts> {
    if lines.is_empty() {
        return None;
    }
    let total_length = lines.iter().map(|p| p.0).sum::<f64>();
    let crossings = lines.iter().map(|p| p.1).sum::<usize>();
    Some(Intercepts {
        lines: lines.len(),
        total_length,
        crossings,
        mean: (crossings > 0).then(|| total_length / crossings as f64),
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn independent_budget() {
        let s = stats(&[9., 10., 11.]).unwrap();
        assert_eq!(s.d10_d50_d90, [9.2, 10., 10.8]);
        let b = s.uncertainty(2., 0.1, 2.).unwrap();
        assert!((b.expanded - 2. * (1_f64 / 3. + 0.04 + 0.01).sqrt()).abs() < 1e-12);
        assert!(s.uncertainty(-1., 1., 2.).is_none());
        assert!(stats(&[1.]).unwrap().uncertainty(1., 0., 2.).is_none());
        assert!(stats(&[]).is_none());
    }
    #[test]
    fn pool_by_total_length() {
        assert_eq!(intercepts(&[(10., 0), (30., 5)]).unwrap().mean, Some(8.));
        assert_eq!(intercepts(&[(2., 0)]).unwrap().mean, None);
    }
}
