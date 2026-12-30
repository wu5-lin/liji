//! Validate the current field against an independent co-registered mask.
use super::particles::Analysis;
use serde::Serialize;
#[derive(Serialize, Debug, Clone, Copy, PartialEq, Eq)]
pub enum Target {
    Foreground,
    Contour,
    Interface,
}
#[derive(Serialize, Debug)]
pub struct Scores {
    pub target: Target,
    pub tolerance_px: usize,
    pub predicted: usize,
    pub annotated: usize,
    pub tp: usize,
    pub fp: usize,
    pub fn_count: usize,
    pub dice: Option<f64>,
    pub iou: Option<f64>,
    pub precision: Option<f64>,
    pub recall: Option<f64>,
    pub f1: Option<f64>,
}
impl Analysis {
    pub fn mask(&self, kind: Target) -> Vec<u8> {
        let mut keep = vec![0; self.labels.iter().max().copied().unwrap_or(0) as usize + 1];
        for p in &self.report.particles {
            keep[p.mask_index + 1] = 255;
        }
        self.labels
            .iter()
            .zip(&self.edges)
            .map(|(&id, &e)| match kind {
                Target::Foreground => keep[id as usize],
                Target::Contour => 255 * u8::from(e != 0),
                Target::Interface => 255 * u8::from(e == 2),
            })
            .collect()
    }
}
pub fn compare(
    pred: &[u8],
    truth: &[u8],
    w: usize,
    target: Target,
    r: usize,
) -> Result<Scores, &'static str> {
    if pred.len() != truth.len()
        || w == 0
        || pred.is_empty()
        || !pred.len().is_multiple_of(w)
        || r > 5
        || (target == Target::Foreground && r != 0)
        || truth.iter().chain(pred).any(|&v| v != 0 && v != 255)
    {
        return Err("需要同尺寸、像素为 0 或 255 的二值图");
    }
    let h = pred.len() / w;
    let close = |a: &[u8], i: usize| {
        let (x, y) = (i % w, i / w);
        (y.saturating_sub(r)..=(y + r).min(h - 1)).any(|b| {
            (x.saturating_sub(r)..=(x + r).min(w - 1))
                .any(|c| b.abs_diff(y).pow(2) + c.abs_diff(x).pow(2) <= r * r && a[b * w + c] > 0)
        })
    };
    let (mut p, mut t, mut hit, mut pm, mut tm) = (0, 0, 0, 0, 0);
    for (i, (&a, &b)) in pred.iter().zip(truth).enumerate() {
        if a != 0 {
            p += 1;
            if b != 0 || r > 0 && close(truth, i) {
                pm += 1;
            }
        }
        if b != 0 {
            t += 1;
            if a != 0 || r > 0 && close(pred, i) {
                tm += 1;
            }
        }
        if a != 0 && b != 0 {
            hit += 1;
        }
    }
    let ratio = |x: usize, y: usize| (y != 0).then(|| x as f64 / y as f64);
    let precision = ratio(pm, p);
    let recall = ratio(tm, t);
    let f1 = if p + t == 0 {
        None
    } else if pm + tm == 0 {
        Some(0.)
    } else {
        let (a, b) = (precision.unwrap(), recall.unwrap());
        Some(2. * a * b / (a + b))
    };
    Ok(Scores {
        target,
        tolerance_px: r,
        predicted: p,
        annotated: t,
        tp: hit,
        fp: p - hit,
        fn_count: t - hit,
        dice: ratio(2 * hit, p + t),
        iou: ratio(hit, p + t - hit),
        precision,
        recall,
        f1,
    })
}
#[test]
fn exact_vs_distance() {
    let a = [255, 0, 0, 255, 0, 0];
    let b = [0, 255, 0, 255, 0, 0];
    let s = compare(&a, &b, 3, Target::Contour, 1).unwrap();
    assert_eq!(s.f1, Some(1.));
    assert_eq!(s.dice, Some(0.5));
    assert_eq!(s.iou, Some(1. / 3.));
    assert!(compare(&a, &b, 3, Target::Foreground, 1).is_err());
    assert!(compare(&a, &[127; 6], 3, Target::Contour, 0).is_err());
    assert_eq!(
        compare(&[0; 6], &[0; 6], 3, Target::Contour, 0)
            .unwrap()
            .dice,
        None
    );
    assert_eq!(
        compare(
            &[0, 0, 255, 0, 0, 0],
            &[0, 0, 0, 255, 0, 0],
            3,
            Target::Contour,
            1
        )
        .unwrap()
        .f1,
        Some(0.)
    );
}
