pub mod material;
pub mod study;
use serde::Serialize;
use std::collections::BTreeMap;
#[derive(Serialize)]
pub struct Group {
    pub name: String,
    pub fields: usize,
    pub count: usize,
    pub mean: Option<f64>,
    pub quantiles: Option<[f64; 3]>,
    pub bins: [usize; 10],
}
#[derive(Serialize)]
pub struct Summary {
    pub upper_um: f64,
    pub groups: Vec<Group>,
}
pub fn pool(fields: impl Iterator<Item = (String, Vec<f64>)>) -> Summary {
    let mut data = BTreeMap::<String, (usize, Vec<f64>)>::new();
    let mut upper = 0f64;
    for (name, ds) in fields {
        let (n, values) = data.entry(name).or_default();
        *n += 1;
        for d in ds {
            upper = upper.max(d);
            values.push(d);
        }
    }
    let groups = data
        .into_iter()
        .map(|(name, (fields, mut values))| {
            values.sort_unstable_by(f64::total_cmp);
            let count = values.len();
            let mean = (count > 0).then(|| values.iter().sum::<f64>() / count as f64);
            let quantiles = mean.map(|_| {
                [0.1, 0.5, 0.9].map(|p| {
                    let t = (count - 1) as f64 * p;
                    let a = values[t as usize];
                    a + (values[t.ceil() as usize] - a) * t.fract()
                })
            });
            let mut bins = [0; 10];
            for d in values {
                bins[((d / upper * 10.) as usize).min(9)] += 1;
            }
            Group {
                name,
                fields,
                count,
                mean,
                quantiles,
                bins,
            }
        })
        .collect();
    Summary {
        upper_um: upper,
        groups,
    }
}
#[test]
fn weighted_groups_and_empty() {
    let s = pool(
        [
            ("A".into(), vec![1., 2., 3.]),
            ("A".into(), vec![10.]),
            ("B".into(), vec![]),
        ]
        .into_iter(),
    );
    assert_eq!(s.groups[0].mean, Some(4.));
    assert_eq!(s.groups[0].quantiles.unwrap()[1], 2.5);
    assert_eq!(s.groups[0].bins[9], 1);
    assert_eq!(s.groups[1].mean, None);
}
