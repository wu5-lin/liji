use crate::geometry::{measure, Point};
use serde::{Deserialize, Serialize};
use std::path::Path;
pub struct Frame {
    pub w: usize,
    pub h: usize,
    pub gray: Vec<u16>,
    pub rgb: Vec<u8>,
    pub bits: u8,
}
impl Frame {
    pub fn load(path: &Path) -> Result<Self, String> {
        let reader = image::ImageReader::open(path).map_err(|e| e.to_string())?;
        let (w, h) = reader.into_dimensions().map_err(|e| e.to_string())?;
        if w == 0 || h == 0 || u64::from(w) * u64::from(h) > 64_000_000 {
            return Err("image too large or empty".into());
        }
        let img = image::open(path).map_err(|e| e.to_string())?;
        if img.width() != w || img.height() != h {
            return Err("image changed".into());
        }
        let (w, h) = (w as usize, h as usize);
        if let image::DynamicImage::ImageLuma16(buffer) = img {
            let gray = buffer.into_raw();
            let lo = *gray.iter().min().unwrap() as f64;
            let hi = *gray.iter().max().unwrap() as f64;
            let mut rgb = Vec::with_capacity(3 * w * h);
            for &v in &gray {
                let x = ((v as f64 - lo) * 255. / (hi - lo).max(1.)).round_ties_even() as u8;
                rgb.extend_from_slice(&[x, x, x]);
            }
            Ok(Self {
                w,
                h,
                gray,
                rgb,
                bits: 16,
            })
        } else {
            if !matches!(
                img.color(),
                image::ColorType::Rgb8
                    | image::ColorType::Rgba8
                    | image::ColorType::L8
                    | image::ColorType::La8
            ) {
                return Err("Use unsigned 8-bit or 16-bit grayscale".into());
            }
            let rgb = img.into_rgb8().into_raw();
            // OpenCV RGB2GRAY 15-bit integer coefficients.
            let gray = rgb
                .as_chunks::<3>()
                .0
                .iter()
                .map(|v| {
                    ((v[0] as u32 * 9798 + v[1] as u32 * 19235 + v[2] as u32 * 3735 + 16384) >> 15)
                        as u16
                })
                .collect();
            Ok(Self {
                w,
                h,
                gray,
                rgb,
                bits: 8,
            })
        }
    }
}
#[derive(Deserialize, Serialize, Default)]
#[serde(default)]
pub struct Region {
    pub points: Vec<Point>,
    pub exclusions: Vec<Vec<Point>>,
    pub threshold: Option<u16>,
    pub dark: bool,
    pub scale: Option<f64>,
}
#[derive(Serialize)]
pub struct Stats {
    pub selected: usize,
    pub valid: usize,
    pub target: usize,
    pub percent: f64,
    pub threshold: u16,
    pub adjacent: [usize; 2],
    pub area: Option<f64>,
    pub components: Vec<(usize, bool)>,
    pub diameters: Vec<f64>,
}
pub struct ResultMap {
    pub stats: Stats,
    pub valid: Vec<u8>,
    pub target: Vec<u8>,
    pub overlay: Vec<u8>,
}
pub(crate) fn fill(f: &Frame, p: &[Point], out: &mut [u8], value: u8) -> Result<(), &'static str> {
    if p.is_empty() {
        out.fill(value);
        return Ok(());
    }
    measure("area", p, None)?;
    if p.iter()
        .any(|&[x, y]| x < 0. || x > f.w as f64 || y < 0. || y > f.h as f64)
    {
        return Err("outside");
    }
    let mut cuts = vec![Vec::new(); f.h];
    for i in 0..p.len() {
        let (mut a, mut b) = (p[i], p[(i + 1) % p.len()]);
        if a[1] > b[1] {
            std::mem::swap(&mut a, &mut b)
        }
        let first = (a[1] - 0.5).ceil() as usize;
        let end = (b[1] - 0.5).ceil() as usize;
        for (row, line) in cuts.iter_mut().enumerate().take(end).skip(first) {
            let x = a[0] + (row as f64 + 0.5 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]);
            line.push(((x - 0.5).ceil() as usize).min(f.w));
        }
    }
    let mut any = false;
    for (line, xs) in out.chunks_exact_mut(f.w).zip(cuts.iter_mut()) {
        xs.sort_unstable();
        for pair in xs.as_chunks::<2>().0 {
            if pair[0] < pair[1] {
                line[pair[0]..pair[1]].fill(value);
                any = true
            }
        }
    }
    if !any {
        return Err("empty selection");
    }
    Ok(())
}
pub(crate) fn otsu(hist: &[usize], total: usize) -> Result<u16, &'static str> {
    if hist.iter().filter(|&&x| x > 0).count() < 2 {
        return Err("uniform");
    }
    let inv = 1. / total as f64;
    let mean = hist
        .iter()
        .enumerate()
        .map(|(i, &v)| (i * v) as f64)
        .sum::<f64>()
        * inv;
    let (mut mu, mut q, mut best, mut level) = (0., 0., 0., 0);
    for (i, &count) in hist.iter().enumerate() {
        let p = count as f64 * inv;
        mu *= q;
        q += p;
        let rest = 1. - q;
        if q.min(rest) < f32::EPSILON as f64 || q.max(rest) > 1. - f32::EPSILON as f64 {
            continue;
        }
        mu = (mu + i as f64 * p) / q;
        let delta = mu - (mean - q * mu) / rest;
        let score = q * rest * delta * delta;
        if score > best {
            best = score;
            level = i as u16;
        }
    }
    Ok(level)
}
// Runs in adjacent rows are connected even when they touch only diagonally.
fn root(parent: &mut [usize], mut i: usize) -> usize {
    while parent[i] != i {
        parent[i] = parent[parent[i]];
        i = parent[i]
    }
    i
}
fn components(w: usize, valid: &[u8], target: &[u8]) -> Vec<(usize, bool)> {
    let mut prev: Vec<(usize, usize, usize)> = vec![];
    let mut now = vec![];
    let mut parent = vec![];
    let mut parts = vec![];
    for (y, row) in target.chunks_exact(w).enumerate() {
        let (mut x, mut j) = (0, 0);
        while x < w {
            if row[x] == 0 {
                x += 1;
                continue;
            }
            let a = x;
            while x < w && row[x] != 0 {
                x += 1
            }
            let b = x;
            // The 3x3 erosion test over a run is equivalent to inspecting its expanded rectangle.
            let edge = a == 0
                || b == w
                || y == 0
                || (y + 1) * w == target.len()
                || (y - 1..=y + 1).any(|r| valid[r * w + a - 1..=r * w + b].contains(&0));
            while j < prev.len() && prev[j].1 < a {
                j += 1
            }
            let mut id = parent.len();
            for &(start, _, other) in &prev[j..] {
                if start > b {
                    break;
                }
                let k = root(&mut parent, other);
                if id == parent.len() {
                    id = k
                } else if k != id {
                    parent[k] = id;
                }
            }
            if id == parent.len() {
                parent.push(id);
                parts.push((0usize, false))
            }
            parts[id].0 += b - a;
            parts[id].1 |= edge;
            now.push((a, b, id));
        }
        std::mem::swap(&mut prev, &mut now);
        now.clear();
    }
    for i in 0..parts.len() {
        let j = root(&mut parent, i);
        if j != i {
            parts[j].0 += parts[i].0;
            parts[j].1 |= parts[i].1;
            parts[i].0 = 0;
        }
    }
    parts.retain(|x| x.0 > 0);
    parts
}
pub fn analyze(
    f: &Frame,
    r: &Region,
    annotation: Option<&[u8]>,
) -> Result<ResultMap, &'static str> {
    let len = f.gray.len();
    let upper = if f.bits == 8 { 255 } else { 65535 };
    if let Some(s) = r.scale {
        let area = s * s * len as f64;
        if s <= 0. || area <= 0. || !area.is_finite() {
            return Err("invalid scale");
        }
    }
    let mut valid = vec![0; len];
    fill(f, &r.points, &mut valid, 1)?;
    let selected = valid.iter().map(|&x| x as usize).sum();
    if let Some(blocked) = annotation {
        if blocked.len() != len {
            return Err("panel mask length");
        }
        for (v, &x) in valid.iter_mut().zip(blocked) {
            if x != 0 {
                *v = 0
            }
        }
    }
    for p in &r.exclusions {
        fill(f, p, &mut valid, 0)?
    }
    let mut hist = vec![0; upper as usize + 1];
    for (&v, &ok) in f.gray.iter().zip(&valid) {
        hist[v as usize] += ok as usize
    }
    let count: usize = hist.iter().sum();
    if count == 0 {
        return Err("no valid pixels");
    }
    let t = match r.threshold {
        Some(v) if v <= upper => v,
        Some(_) => return Err("threshold"),
        None => otsu(&hist, count)?,
    };
    let classify = |level: u16| {
        let n = hist[..=level as usize].iter().sum();
        if r.dark {
            n
        } else {
            count - n
        }
    };
    let n = classify(t);
    let mut target = vec![0; len];
    let mut overlay = f.rgb.clone();
    for (((&ok, &v), m), rgb) in valid
        .iter()
        .zip(&f.gray)
        .zip(&mut target)
        .zip(overlay.as_chunks_mut::<3>().0.iter_mut())
    {
        if ok == 0 {
            for channel in rgb {
                *channel /= 4
            }
        } else if (v <= t) == r.dark {
            *m = 1;
            for (c, add) in rgb.iter_mut().zip([68, 452, 370]) {
                *c = ((*c as u16 + add) / 3) as u8
            }
        }
    }
    let parts = components(f.w, &valid, &target);
    let diameters = parts
        .iter()
        .filter(|x| !x.1)
        .map(|x| 2. * (x.0 as f64 / std::f64::consts::PI).sqrt() * r.scale.unwrap_or(1.))
        .collect();
    let stats = Stats {
        selected,
        valid: count,
        target: n,
        threshold: t,
        adjacent: [
            classify(t.saturating_sub(1)),
            classify(t.saturating_add(1).min(upper)),
        ],
        percent: 100. * n as f64 / count as f64,
        area: r.scale.map(|s| n as f64 * (s * s)),
        components: parts,
        diameters,
    };
    Ok(ResultMap {
        stats,
        valid,
        target,
        overlay,
    })
}
