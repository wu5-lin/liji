pub use stack::layer_count;
mod stack;
fn sample(f: &Frame, [x, y]: Point) -> f64 {
    let x = x - 0.5;
    let y = y - 0.5;
    let j = y as usize;
    let k = x as usize;
    let r = (k + 1).min(f.w - 1);
    let fx = x - k as f64;
    let fy = y - j as f64;
    let row = |t: usize| (1. - fx) * f.gray[t * f.w + k] as f64 + fx * f.gray[t * f.w + r] as f64;
    (1. - fy) * row(j) + fy * row((j + 1).min(f.h - 1))
}
use crate::roi::Frame;
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;
pub type Point = [f64; 2];
type Result<T> = std::result::Result<T, &'static str>;
fn sub(a: Point, b: Point) -> Point {
    [a[0] - b[0], a[1] - b[1]]
}
fn cross(a: Point, b: Point, c: Point) -> f64 {
    let [x, y] = sub(b, a);
    let [u, v] = sub(c, a);
    x * v - y * u
}
fn dot(a: Point, b: Point) -> f64 {
    a[0] * b[0] + a[1] * b[1]
}
fn distance(a: Point, b: Point) -> f64 {
    let [x, y] = sub(a, b);
    x.hypot(y)
}
fn intersects(a: Point, b: Point, c: Point, d: Point) -> bool {
    for k in 0..2 {
        if a[k].min(b[k]).max(c[k].min(d[k])) > a[k].max(b[k]).min(c[k].max(d[k])) {
            return false;
        }
    }
    cross(a, b, c) * cross(a, b, d) <= 0. && cross(c, d, a) * cross(c, d, b) <= 0.
}
pub fn measure(kind: &str, p: &[Point], scale: Option<f64>) -> Result<f64> {
    let n = p.len();
    if n > 4096
        || p.iter()
            .enumerate()
            .any(|(i, q)| !q.iter().all(|v| v.is_finite()) || p[..i].contains(q))
    {
        return Err("invalid points");
    }
    let s = scale.unwrap_or(1.);
    if !s.is_finite() || s <= 0. {
        return Err("scale");
    }
    let value = match (kind, p) {
        ("length", [a, b]) => distance(*a, *b) * s,
        ("angle", [a, b, c]) => {
            cross(*b, *a, *c).abs().atan2(dot(sub(*a, *b), sub(*c, *b))) * (180. / PI)
        }
        ("area", _) if n >= 3 => {
            let mut sum: f64 = 0.;
            let mut correction = 0.;
            for i in 0..n {
                let (prev, a, b) = (p[(i + n - 1) % n], p[i], p[(i + 1) % n]);
                if cross(prev, a, b) == 0. && dot(sub(prev, a), sub(b, a)) > 0. {
                    return Err("overlap");
                }
                for j in i + 2..n {
                    if !(i == 0 && j == n - 1) && intersects(a, b, p[j], p[(j + 1) % n]) {
                        return Err("crossing");
                    }
                }
                let v = cross(p[0], a, b);
                let t = sum + v;
                correction += if sum.abs() >= v.abs() {
                    (sum - t) + v
                } else {
                    (v - t) + sum
                };
                sum = t;
            }
            (sum + correction).abs() / 2. * s * s
        }
        _ => return Err("point count"),
    };
    if !value.is_finite() || (kind != "angle" && value <= 0.) {
        return Err("out of range");
    }
    Ok(value)
}
#[derive(Clone, Deserialize, Serialize)]
pub struct Query {
    pub kind: String,
    pub points: Vec<Point>,
    #[serde(default)]
    pub count: usize,
    #[serde(default)]
    pub spacing: f64,
}
#[derive(Serialize, Debug)]
pub struct Reading {
    pub value: f64,
    pub sections: Vec<Option<[Point; 2]>>,
    pub sd: Option<f64>,
}
fn median(x: &[f64]) -> f64 {
    let mut vals = x.to_vec();
    vals.sort_by(f64::total_cmp);
    (vals[(vals.len() - 1) / 2] + vals[vals.len() / 2]) / 2.
}
fn deviation(x: &[f64], ddof: usize) -> f64 {
    let mean = x.iter().sum::<f64>() / x.len() as f64;
    (x.iter().map(|v| (v - mean) * (v - mean)).sum::<f64>() / (x.len() - ddof) as f64).sqrt()
}
fn crossing(x: &[f64], cut: f64) -> Result<f64> {
    let bright = x[x.len() - 1] > cut;
    let inside = |v: &f64| if bright { *v > cut } else { *v < cut };
    let k = x.iter().position(inside).ok_or("ambiguous")?;
    if k == 0 || !x[k..].iter().all(inside) || (k > 1 && x[k - 1] == cut && x[k - 2] == cut) {
        return Err("ambiguous");
    }
    Ok((k - 1) as f64 + (cut - x[k - 1]) / (x[k] - x[k - 1]))
}
fn section(f: &Frame, a: Point, b: Point, polarity: f64) -> Result<([Point; 2], f64)> {
    for [x, y] in [a, b] {
        if !(x >= 0.5 && x <= f.w as f64 - 0.5 && y >= 0.5 && y <= f.h as f64 - 0.5) {
            return Err("outside");
        }
    }
    let len = distance(a, b);
    if len <= 0. {
        return Err("short");
    }
    let half = (len * 2.).ceil() as usize;
    let n = 2 * half;
    let nf = n as f64;
    let [dx, dy] = sub(b, a);
    let mut signal: Vec<f64> = (0..=n)
        .map(|i| {
            let [x, y] = if i == n {
                b
            } else {
                [a[0] + i as f64 * (dx / nf), a[1] + i as f64 * (dy / nf)]
            };
            sample(f, [x, y])
        })
        .collect();
    let m = (2. * nf / len) as usize + 1;
    let r = (0.5 * nf / len) as usize;
    let left = &signal[..m];
    let right = &signal[n + 1 - m..];
    let (l, c, u) = (
        median(left),
        median(&signal[half - r..=half + r]),
        median(right),
    );
    if (c - l) * (c - u) <= 0. {
        return Err("no_band");
    }
    if (c - l) * polarity < 0. {
        return Err("polarity");
    }
    for (window, bg) in [(left, l), (right, u)] {
        if (c - bg).abs() < 4_f64.max(4. * deviation(window, 0)) {
            return Err("contrast");
        }
        if (signal[half] - (c + bg) / 2.) * (c - bg) <= 0. {
            return Err("ambiguous");
        }
    }
    let start = crossing(&signal[..=half], (l + c) / 2.)?;
    signal[half..].reverse();
    let end = crossing(&signal[half..], (u + c) / 2.)?;
    if start.min(end) * len / nf <= 2. || (nf - start - end) * len / nf < 2. {
        return Err("unresolved");
    }
    let at = |k: f64| [a[0] + dx * k / nf, a[1] + dy * k / nf];
    Ok(([at(start), at(nf - end)], c - l))
}
impl Query {
    /// First two points define the normal. The third sets signed travel along the tangent.
    pub fn scan(&self, f: &Frame, scale: Option<f64>) -> Result<Reading> {
        let &[a, b, c] = self.points.as_slice() else {
            return Err("point count");
        };
        let len = distance(a, b);
        if !len.is_finite()
            || len < 8.
            || !(1. ..=999.).contains(&self.spacing)
            || self
                .points
                .iter()
                .any(|&[x, y]| !(x >= 0. && x <= f.w as f64 && y >= 0. && y <= f.h as f64))
        {
            return Err("invalid scan");
        }
        let tangent = [(a[1] - b[1]) / len, (b[0] - a[0]) / len];
        let travel = dot(sub(c, a), tangent);
        let steps = (travel.abs() / self.spacing).floor() as usize;
        if !(1..=4095).contains(&steps) || len * (steps + 1) as f64 > 8_000_000. {
            return Err("scan range");
        }
        let (first, polarity) = section(f, a, b, 0.)?;
        let mut sections = vec![Some(first)];
        let mut widths = vec![distance(first[0], first[1])];
        for i in 1..=steps {
            let d = i as f64 * self.spacing * travel.signum();
            let shift = |[x, y]: Point| [x + d * tangent[0], y + d * tangent[1]];
            let pair = section(f, shift(a), shift(b), polarity).ok().map(|t| t.0);
            if let Some([l, r]) = pair {
                widths.push(distance(l, r));
            }
            sections.push(pair);
        }
        let s = scale.unwrap_or(1.);
        let value = widths.iter().sum::<f64>() / widths.len() as f64 * s;
        if !(value > 0. && value.is_finite()) {
            return Err("scale");
        }
        Ok(Reading {
            value,
            sections,
            sd: (widths.len() > 1).then(|| deviation(&widths, 1) * s),
        })
    }

    pub fn read(&self, f: &Frame, scale: Option<f64>) -> Result<Reading> {
        if self.kind == "stack" {
            return stack::read(self, f, scale);
        }
        if self.kind == "layers" {
            if !(3..=257).contains(&self.points.len())
                || self.points.iter().any(|&[x, y]| {
                    !x.is_finite()
                        || !y.is_finite()
                        || x < 0.
                        || y < 0.
                        || x > f.w as f64
                        || y > f.h as f64
                })
            {
                return Err("Invalid layer points");
            }
            let a = self.points[0];
            let b = *self.points.last().unwrap();
            let value = measure("length", &[a, b], scale)?;
            let axis = sub(b, a);
            let norm = axis[0] * axis[0] + axis[1] * axis[1];
            if norm == 0. || !value.is_finite() || value <= 0. {
                return Err("Invalid layer axis");
            }
            let mut previous = 0.;
            let mut start = a;
            let mut sections = Vec::new();
            for &p in &self.points[1..] {
                let d = sub(p, a);
                let t = (d[0] * axis[0] + d[1] * axis[1]) / norm;
                if t <= previous || t > 1. {
                    return Err("Mark interfaces in order along the normal");
                }
                let end = if t == 1. {
                    b
                } else {
                    [a[0] + axis[0] * t, a[1] + axis[1] * t]
                };
                sections.push(Some([start, end]));
                previous = t;
                start = end;
            }
            return Ok(Reading {
                value,
                sections,
                sd: None,
            });
        }
        if self.kind == "scan" {
            return self.scan(f, scale);
        }
        if !matches!(self.kind.as_str(), "width" | "film") {
            let kind = match self.kind.as_str() {
                "film_manual" => "length",
                "intercept" if self.count <= 1_000_000 => "length",
                s => s,
            };
            return Ok(Reading {
                value: measure(kind, &self.points, scale)?,
                sections: vec![],
                sd: None,
            });
        }
        let &[a, b] = self.points.as_slice() else {
            return Err("point count");
        };
        if !matches!(self.count, 1 | 3 | 5 | 7 | 9)
            || !self.spacing.is_finite()
            || self.spacing <= 0.
        {
            return Err("settings");
        }
        let len = distance(a, b);
        if len < 8. || !len.is_finite() {
            return Err("short");
        }
        let (center, polarity) = section(f, a, b, 0.)?;
        let half = (self.count / 2) as i32;
        let mut sections = vec![];
        let mut widths = vec![];
        for i in -half..=half {
            let d = i as f64 * self.spacing;
            let shift = |[x, y]: Point| [x + (a[1] - b[1]) / len * d, y + (b[0] - a[0]) / len * d];
            let edges = if i == 0 {
                Some(center)
            } else {
                section(f, shift(a), shift(b), polarity).ok().map(|x| x.0)
            };
            if let Some([p, q]) = edges {
                widths.push(distance(p, q))
            }
            sections.push(edges);
        }
        let s = scale.unwrap_or(1.);
        let value = widths.iter().sum::<f64>() / widths.len() as f64 * s;
        if !(value > 0. && value.is_finite()) {
            return Err("scale");
        }
        Ok(Reading {
            value,
            sections,
            sd: (widths.len() > 1).then(|| deviation(&widths, 1) * s),
        })
    }
}

#[test]
fn layer_projection_preserves_total_and_order() {
    let f = Frame {
        w: 32,
        h: 32,
        gray: vec![0; 1024],
        rgb: vec![0; 3072],
        bits: 8,
    };
    let mut q = Query {
        kind: "layers".into(),
        points: vec![[1., 1.], [5., 4.], [7., 9.], [13., 17.]],
        count: 1,
        spacing: 1.,
    };
    let r = q.read(&f, Some(0.5)).unwrap();
    assert_eq!(r.value, 10.);
    let lengths: Vec<_> = r
        .sections
        .iter()
        .map(|s| {
            let [a, b] = s.unwrap();
            distance(a, b) * 0.5
        })
        .collect();
    for (v, expected) in lengths.iter().zip([2.4, 2.6, 5.]) {
        assert!((v - expected).abs() < 1e-10);
    }
    q.points.swap(1, 2);
    assert!(q.read(&f, None).is_err());
    q.points[3] = q.points[0];
    assert!(q.read(&f, None).is_err());
}

#[test]
fn automatic_stack() {
    for bits in [8, 16] {
        let mut f=Frame{w:100,h:100,gray:(0..10000).map(|i|match i/100{20..=34=>80,35..=59=>190,60..=79=>100,_=>20}*if bits==8{1}else{257}).collect(),rgb:vec![],bits};
        let q = Query {
            kind: "stack".into(),
            points: vec![[15., 5.], [15., 95.], [75., 5.]],
            count: 0,
            spacing: 10.,
        };
        let r = q.read(&f, Some(0.5)).unwrap();
        assert_eq!(r.sections.len(), 21);
        assert!((r.value - 30.).abs() < 1e-9);
        for (j, s) in r.sections.iter().enumerate() {
            let [a, b] = s.unwrap();
            assert!((distance(a, b) - [15., 25., 20.][j % 3]).abs() < 1e-9);
        }
        for row in f.gray.chunks_mut(100) {
            row[34..36].fill(0);
        }
        let r = q.read(&f, None).unwrap();
        assert_eq!(r.sections.iter().filter(|s| s.is_none()).count(), 3);
        f.gray.fill(10);
        assert!(q.read(&f, None).is_err());
    }
}
