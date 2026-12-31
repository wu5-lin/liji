//! Measurements on the union of closed unit pixel squares.
use serde::Serialize;
use std::f64::consts::PI;
type P = (i64, i64);
fn cross(a: P, b: P, c: P) -> i64 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}
fn distance(a: P, b: P) -> f64 {
    ((a.0 - b.0) as f64).hypot((a.1 - b.1) as f64)
}
fn hull(mut points: Vec<P>) -> Vec<P> {
    points.sort_unstable();
    points.dedup();
    let mut h = Vec::new();
    for reverse in [false, true] {
        if reverse {
            points.reverse();
        }
        let base = h.len();
        for &p in &points {
            while h.len() >= base + 2 && cross(h[h.len() - 2], h[h.len() - 1], p) <= 0 {
                h.pop();
            }
            h.push(p);
        }
        h.pop();
    }
    h
}
#[derive(Debug, Default, Serialize)]
pub struct Shape {
    pub perimeter_um: f64,
    pub max_feret_um: f64,
    pub min_feret_um: f64,
    pub aspect_ratio: f64,
    pub circularity: f64,
    pub solidity: f64,
    pub eccentricity: f64,
    pub angle_deg: Option<f64>,
    pub major_um: f64,
    pub minor_um: f64,
}
#[derive(Default)]
pub(crate) struct Outline {
    points: Vec<P>,
    edges: usize,
}
impl Outline {
    // Only endpoints of horizontal runs can contribute convex hull vertices.
    pub fn add(&mut self, x: usize, y: usize, left: bool, right: bool, top: bool) {
        self.edges += left as usize + right as usize + 2 * top as usize;
        let (x, y) = (x as i64, y as i64);
        if left {
            self.points.extend([(x, y), (x, y + 1)]);
        }
        if right {
            self.points.extend([(x + 1, y), (x + 1, y + 1)]);
        }
    }
    pub fn measure(self, n: f64, scale: f64, xx: f64, yy: f64, xy: f64) -> Shape {
        let h = hull(self.points);
        let mut k = 1;
        let mut twice = 0;
        let mut max = 0.0_f64;
        let mut min = f64::INFINITY;
        for (i, &a) in h.iter().enumerate() {
            let b = h[(i + 1) % h.len()];
            twice += cross(h[0], a, b);
            while cross(a, b, h[(k + 1) % h.len()]) > cross(a, b, h[k]) {
                k = (k + 1) % h.len();
            }
            let height = cross(a, b, h[k]);
            min = min.min(height as f64 / distance(a, b));
            for c in [h[k], h[(k + 1) % h.len()]] {
                max = max.max(distance(a, c)).max(distance(b, c));
            }
        }
        // Intrinsic variance of a unit square along either axis is 1/12.
        let trace = xx + yy + 1. / 6.;
        let gap = (xx - yy).hypot(2. * xy);
        let large = (trace + gap) / 2.;
        let small = ((trace - gap) / 2.).max(1. / 12.);
        Shape {
            perimeter_um: self.edges as f64 * scale,
            max_feret_um: max * scale,
            min_feret_um: min * scale,
            aspect_ratio: (large / small).sqrt(),
            circularity: 4. * PI * n / (self.edges as f64).powi(2),
            solidity: 2. * n / twice as f64,
            eccentricity: (1. - small / large).max(0.).sqrt(),
            angle_deg: (gap > trace * 1e-10)
                .then(|| ((2. * xy).atan2(xx - yy).to_degrees() / 2.).rem_euclid(180.)),
            major_um: 4. * large.sqrt() * scale,
            minor_um: 4. * small.sqrt() * scale,
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn calipers_match_exhaustive_support_lines() {
        for seed in 1..100 {
            let mut o = Outline::default();
            for y in 0..13 {
                for x in 0..17 {
                    if (x * 17 + y * 31 + x * y * seed) % 23 < 5 {
                        o.add(x, y, true, true, true);
                    }
                }
            }
            let h = hull(o.points.clone());
            let mut min = f64::INFINITY;
            let mut max = 0_f64;
            for (i, &a) in h.iter().enumerate() {
                let b = h[(i + 1) % h.len()];
                let mut width = 0_f64;
                for &p in &h {
                    max = max.max(distance(a, p));
                    width = width.max(cross(a, b, p) as f64 / distance(a, b));
                }
                min = min.min(width);
            }
            let s = o.measure(1., 1., 0., 0., 0.);
            assert_eq!((s.min_feret_um, s.max_feret_um), (min, max));
        }
    }
}

#[test]
fn standard_rectangle_and_rotation() {
    use crate::particles::{measure, Settings};
    use crate::roi::Frame;
    for vertical in [false, true] {
        let mut labels = vec![0; 96 * 96];
        for y in 20..40 {
            for x in 10..50 {
                labels[if vertical { x * 96 + y } else { y * 96 + x }] = 1;
            }
        }
        let frame = Frame {
            w: 96,
            h: 96,
            gray: vec![80; 96 * 96],
            bits: 8,
            rgb: vec![80; 96 * 96 * 3],
        };
        let a = measure(
            &frame,
            frame.gray.clone(),
            labels,
            0.25,
            Settings::default(),
            100,
            1,
        );
        let p = &a.report.particles[0];
        let m = &p.shape;
        assert_eq!(p.area_um2, 50.);
        assert_eq!(m.perimeter_um, 30.);
        assert_eq!(m.min_feret_um, 5.);
        assert_eq!(m.max_feret_um, 125_f64.sqrt());
        assert_eq!(m.solidity, 1.);
        assert!((m.aspect_ratio - 2.).abs() < 1e-12);
        assert_eq!(m.angle_deg, Some(if vertical { 90. } else { 0. }));
        assert!((m.eccentricity - 0.75_f64.sqrt()).abs() < 1e-12);
        assert!((m.circularity - 2. * PI / 9.).abs() < 1e-12);
    }
}
