use crate::{
    roi::{otsu, Frame},
    split::{reflect, watershed},
};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Serialize, Deserialize, Clone, Copy, PartialEq)]
pub struct Settings {
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub conservative: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub background: usize,
    pub min_um: f64,
    pub max_um: f64,
    pub offset: i32,
    pub dark: bool,
    pub split: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub geodesic: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub adaptive: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub sensitivity: bool,
    pub drop_border: bool,
}
fn is_zero(n: &usize) -> bool {
    *n == 0
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            min_um: 0.5,
            max_um: 20.,
            offset: 0,
            dark: false,
            split: true,
            geodesic: false,
            conservative: false,
            background: 0,
            adaptive: false,
            sensitivity: false,
            drop_border: true,
        }
    }
}
#[derive(Serialize)]
pub struct Particle {
    // Derived metrics stay outside the v1.0 project fingerprint.
    #[serde(skip)]
    pub shape: crate::shape::Shape,
    pub mask_index: usize,
    pub area_px: usize,
    pub diameter_um: f64,
    pub area_um2: f64,
    pub center_xy: [f64; 2],
    pub touches_border: bool,
}
#[derive(Serialize)]
pub struct Report {
    pub settings: Settings,
    pub threshold: i32,
    pub scale: f64,
    pub total: usize,
    pub mean_um: Option<f64>,
    pub d10_d50_d90_um: Option<[f64; 3]>,
    pub histogram: [usize; 10],
    pub particles: Vec<Particle>,
}
pub struct Analysis {
    width: usize,
    spatial: std::sync::OnceLock<crate::spatial::Spatial>,
    pub edges: Vec<u8>,
    pub report: Report,
    pub gray: Vec<u16>,
    pub labels: Vec<u32>,
}

fn blur(image: &[u16], w: usize) -> Vec<u16> {
    let h = image.len() / w;
    let mut tmp = vec![0u32; image.len()];
    let mut out = vec![0u16; image.len()];
    let taps: Vec<[usize; 5]> = (0..w)
        .map(|x| std::array::from_fn(|i| reflect(x as isize + i as isize - 2, w)))
        .collect();
    for (input, row) in image.chunks_exact(w).zip(tmp.chunks_exact_mut(w)) {
        for (out, &[a, b, c, d, e]) in row.iter_mut().zip(&taps) {
            let p = |i: usize| input[i] as u32;
            *out = p(a) + 4 * p(b) + 6 * p(c) + 4 * p(d) + p(e);
        }
    }
    for y in 0..h {
        let [a, b, c, d, e] = std::array::from_fn(|i| reflect(y as isize + i as isize - 2, h));
        for x in 0..w {
            let p = |i: usize| tmp[i * w + x];
            out[y * w + x] = ((p(a) + 4 * p(b) + 6 * p(c) + 4 * p(d) + p(e) + 128) >> 8) as u16;
        }
    }
    out
}

// Consume each matching component in scan order with a reusable flood queue.
fn visit(image: &mut [u8], w: usize, value: u8, diagonal: bool, mut handle: impl FnMut(&[usize])) {
    let h = image.len() / w;
    let mut q = vec![];
    for start in 0..image.len() {
        if image[start] != value {
            continue;
        }
        image[start] = 2;
        q.clear();
        q.push(start);
        let mut k = 0;
        while k < q.len() {
            let i = q[k];
            k += 1;
            let (x, y) = (i % w, i / w);
            for r in y.saturating_sub(1)..=(y + 1).min(h - 1) {
                for c in x.saturating_sub(1)..=(x + 1).min(w - 1) {
                    if !diagonal && r != y && c != x {
                        continue;
                    }
                    let j = r * w + c;
                    if image[j] == value {
                        image[j] = 2;
                        q.push(j);
                    }
                }
            }
        }
        handle(&q);
    }
}
fn edge(i: usize, w: usize, n: usize) -> bool {
    i < w || i >= n - w || i.is_multiple_of(w) || i % w == w - 1
}
// OpenCV adaptiveThreshold with Gaussian C, replicated edges and 8-bit rounding.
// Python uses THRESH_BINARY_INV before its optional invert flag.
fn local_mask(img: &[u16], w: usize, invert: bool) -> Vec<u8> {
    let h = img.len() / w;
    let weights: [f64; 26] = std::array::from_fn(|i| (-(i as f64).powi(2) / 128.).exp());
    let sum = weights[0] + 2. * weights[1..].iter().sum::<f64>();
    let k = weights.map(|x| (x / sum) as f32);
    let mut tmp = vec![0f32; img.len()];
    for (row, out) in img.chunks_exact(w).zip(tmp.chunks_exact_mut(w)) {
        for (x, v) in out.iter_mut().enumerate() {
            *v = row[x] as f32 * k[0];
            for (d, &a) in k.iter().enumerate().skip(1) {
                *v = a.mul_add(
                    (row[x.saturating_sub(d)] + row[(x + d).min(w - 1)]) as f32,
                    *v,
                );
            }
        }
    }
    let mut result = Vec::with_capacity(img.len());
    let mut mean = vec![0f32; w];
    for y in 0..h {
        for (v, t) in mean.iter_mut().zip(&tmp[y * w..]) {
            *v = *t * k[0];
        }
        for (d, &a) in k.iter().enumerate().skip(1) {
            let lo = y.saturating_sub(d) * w;
            let hi = (y + d).min(h - 1) * w;
            for x in 0..w {
                mean[x] = a.mul_add(tmp[lo + x] + tmp[hi + x], mean[x]);
            }
        }
        result.extend(
            mean.iter()
                .zip(&img[y * w..])
                .map(|(m, &v)| u8::from((v as f32 <= m.round_ties_even() - 15.) ^ invert)),
        );
    }
    result
}
fn binary(gray: &[u16], w: usize, s: Settings, bits: u8) -> Result<(Vec<u8>, i32), &'static str> {
    let img = blur(gray, w);
    if s.adaptive {
        if bits != 8 {
            return Err("自适应高斯阈值仅支持 8 位，请对 16 位原图使用全局模式");
        }
        return Ok((local_mask(&img, w, s.dark), -1));
    }
    let mut hist = vec![0; 1usize << bits];
    let unit = if bits == 16 { 257.0 } else { 1.0 };
    for &v in &img {
        hist[v as usize] += 1;
    }
    let t = otsu(&hist, img.len()).map_err(|_| "灰度单一，无法自动分割")? as i32 + s.offset;
    let order = |rank: usize| {
        let mut count = 0;
        hist.iter()
            .position(|&v| {
                count += v;
                count > rank
            })
            .unwrap() as f64
    };
    let median = (order((img.len() - 1) / 2) + order(img.len() / 2)) / 2.;
    let sign = if s.dark { -1. } else { 1. };
    let diff = (t as f64 - median) * sign;
    let mut mask: Vec<u8> = img
        .iter()
        .map(|&v| (((v as i32 - t) as f64) * sign > 0.) as u8)
        .collect();
    if diff >= 15. * unit {
        let low = (t as f64 - sign * (0.3 * diff).min(20. * unit)).clamp(1., 255. * unit - 1.);
        let mut weak: Vec<u8> = img
            .iter()
            .map(|&v| (((v as f64 - low) * sign) > 0.) as u8)
            .collect();
        visit(&mut weak, w, 1, false, |q| {
            if q.iter().any(|&i| mask[i] != 0) {
                for &i in q {
                    mask[i] = 1;
                }
            }
        });
    }
    let mut holes = mask.clone();
    visit(&mut holes, w, 0, false, |q| {
        if q.len() <= 256 && !q.iter().any(|&i| edge(i, w, mask.len())) {
            for &i in q {
                mask[i] = 1;
            }
        }
    });
    Ok((mask, t))
}
fn bounds(q: &[usize], w: usize) -> [usize; 4] {
    let mut b = [usize::MAX, usize::MAX, 0, 0];
    for &i in q {
        let (x, y) = (i % w, i / w);
        b = [b[0].min(x), b[1].min(y), b[2].max(x + 1), b[3].max(y + 1)];
    }
    b
}
/// Rank actual candidate masks on a bounded preview. No labels or physical sizes are inferred.
pub fn recommend(f: &Frame, excluded: Option<&[u8]>) -> Option<Settings> {
    if f.w < 8
        || f.h < 8
        || !matches!(f.bits, 8 | 16)
        || excluded.is_some_and(|m| m.len() != f.gray.len())
    {
        return None;
    }
    let step = f.w.max(f.h).div_ceil(320);
    let w = f.w.div_ceil(step);
    let h = f.h.div_ceil(step);
    if w < 8 || h < 8 {
        return None;
    }
    let mut image = Vec::with_capacity(w * h);
    let mut valid = Vec::with_capacity(w * h);
    let (mut sum, mut sq, mut n) = (0., 0., 0.);
    for y in (0..f.h).step_by(step) {
        for x in (0..f.w).step_by(step) {
            let i = y * f.w + x;
            let ok = excluded.is_none_or(|m| m[i] == 0);
            valid.push(ok);
            image.push(f.gray[i]);
            if ok {
                let v = f.gray[i] as f64;
                sum += v;
                sq += v * v;
                n += 1.;
            }
        }
    }
    if n < 32. || sq * n <= sum * sum {
        return None;
    }
    let mean = sum / n;
    for (i, v) in image.iter_mut().enumerate() {
        if !valid[i] {
            *v = mean.round() as u16;
        }
    }
    let mut best = None;
    let mut high = f64::NEG_INFINITY;
    let shift = ((sq / n - mean * mean).sqrt() * 0.18)
        .round()
        .clamp(1., 255.) as i32;
    for dark in [true, false] {
        for (adaptive, offset) in [(false, 0), (false, -shift), (false, shift), (true, 0)] {
            if adaptive && f.bits != 8 {
                continue;
            }
            let s = Settings {
                dark,
                adaptive,
                offset,
                ..Default::default()
            };
            let Ok((mask, _)) = binary(&image, w, s, f.bits) else {
                continue;
            };
            let (mut k, mut intensity, mut rim, mut outside) = (0., 0., 0., 0_f64);
            for (i, &v) in mask.iter().enumerate() {
                if !valid[i] {
                    continue;
                }
                let fg = v as f64;
                k += fg;
                intensity += fg * image[i] as f64;
                let x = i % w;
                let y = i / w;
                if x < w / 16 + 1 || x >= w - w / 16 - 1 || y < h / 16 + 1 || y >= h - h / 16 - 1 {
                    rim += fg;
                    outside += 1.;
                }
            }
            if k < 4. || k >= n - 3. {
                continue;
            }
            let separation = (intensity - k * mean).powi(2) * n / (k * (n - k) * (sq - sum * mean));
            let score = separation - 0.45 * rim / outside.max(1_f64) - 0.15 * k / n;
            if score > high {
                best = Some(s);
                high = score;
            }
        }
    }
    best
}

#[cfg(test)]
fn segment(mask: Vec<u8>, w: usize, split: bool) -> (Vec<u32>, usize) {
    segment_impl(mask, w, split, None)
}
fn segment_impl(
    mut mask: Vec<u8>,
    w: usize,
    split: bool,
    enhanced: Option<(&[u16], u8, bool)>,
) -> (Vec<u32>, usize) {
    let mut labels = vec![0u32; mask.len()];
    let mut count = 0;
    visit(&mut mask, w, 1, true, |q| {
        if let Some((gray, bits, conservative)) = enhanced {
            if q.len() >= 100 {
                let [x, y, r, b] = bounds(q, w);
                let stride = r - x + 2;
                let size = (b - y + 2) * stride;
                if size <= 16_000_000 {
                    let mut part = vec![0; size];
                    let mut levels = vec![0; size];
                    let local = |i: usize| (i / w - y + 1) * stride + (i % w - x + 1);
                    for &i in q {
                        part[local(i)] = 1;
                        levels[local(i)] = gray[i];
                    }
                    if let Some(ids) = crate::boundary::partition(
                        &part,
                        &levels,
                        stride,
                        q.len(),
                        bits,
                        conservative,
                    ) {
                        let start = count;
                        for &i in q {
                            labels[i] = start + ids[local(i)];
                            count = count.max(labels[i]);
                        }
                        return;
                    }
                }
            }
        } else if split && q.len() > 800 {
            let [x, y, r, b] = bounds(q, w);
            let stride = r - x;
            let mut part = vec![0; (b - y) * stride];
            for &i in q {
                part[(i / w - y) * stride + i % w - x] = 1;
            }
            if watershed(&mut part, stride, q.len()) {
                visit(&mut part, stride, 1, false, |chunk| {
                    count += 1;
                    for &i in chunk {
                        labels[(y + i / stride) * w + x + i % stride] = count;
                    }
                });
                return;
            }
        }
        count += 1;
        for &i in q {
            labels[i] = count;
        }
    });
    (labels, count as usize)
}

#[derive(Default, Clone)]
struct Moments {
    n: usize,
    x: f64,
    y: f64,
    xx: f64,
    yy: f64,
    xy: f64,
    light: f64,
    xmin: usize,
    ymin: usize,
    xmax: usize,
    ymax: usize,
    border: bool,
}
impl Moments {
    fn is_bar(&self) -> bool {
        let n = self.n as f64;
        if self.light <= 200. * n
            || n <= 0.9 * ((self.xmax - self.xmin + 1) * (self.ymax - self.ymin + 1)) as f64
        {
            return false;
        }
        let a = self.xx - self.x * self.x / n;
        let b = self.yy - self.y * self.y / n;
        let d = (a - b).hypot(2. * (self.xy - self.x * self.y / n));
        a + b + d > 9. * (a + b - d)
    }
}
pub fn analyze(
    f: &Frame,
    mask: Option<&[u8]>,
    scale: f64,
    s: Settings,
) -> Result<Analysis, &'static str> {
    if !matches!(f.bits, 8 | 16) {
        return Err("仅支持 8 或 16 位图像");
    }
    if !(scale > 0.
        && (scale * scale * f.gray.len() as f64).is_finite()
        && scale * scale > 0.
        && s.min_um >= 0.
        && s.max_um > s.min_um
        && s.max_um.is_finite()
        && (-255..=255).contains(&s.offset))
    {
        return Err("请检查标定和粒径范围");
    }
    let mut gray: Vec<u16> = f.gray.clone();
    if let Some(blocked) = mask {
        if blocked.len() != gray.len() {
            return Err("标注掩膜尺寸错误");
        }
        let mut sum = 0u64;
        let mut n = 0;
        for (&v, &b) in gray.iter().zip(blocked) {
            if b == 0 {
                sum += v as u64;
                n += 1;
            }
        }
        if n == 0 {
            return Err("排除后没有有效像素");
        }
        let mean = (sum as f64 / n as f64).round_ties_even() as u16;
        for (v, &b) in gray.iter_mut().zip(blocked) {
            if b != 0 {
                *v = mean;
            }
        }
    }
    if !s.valid_mode() {
        return Err("Invalid refinement parameters / 请检查分割选项");
    }
    let (mut binary, threshold) = if s.background > 0 {
        let filtered = blur(&gray, f.w);
        crate::refine::level(&filtered, f.w, f.bits, mask, s.dark, s.background, s.offset)?
    } else {
        binary(&gray, f.w, s, f.bits)?
    };
    // Keep the mean fill for preprocessing parity, but never seed or grow through annotations.
    if s.geodesic {
        if !s.split {
            return Err("晶界增强需要启用拆分");
        }
        if let Some(blocked) = mask {
            for (v, &m) in binary.iter_mut().zip(blocked) {
                if m != 0 {
                    *v = 0;
                }
            }
        }
    }
    let (labels, total) = segment_impl(
        binary,
        f.w,
        s.split,
        (s.split && s.geodesic).then_some((&gray, f.bits, s.conservative)),
    );
    Ok(measure(f, gray, labels, scale, s, threshold, total))
}
pub fn measure(
    f: &Frame,
    gray: Vec<u16>,
    labels: Vec<u32>,
    scale: f64,
    s: Settings,
    threshold: i32,
    total: usize,
) -> Analysis {
    let mut sums = vec![
        Moments {
            xmin: f.w,
            ymin: f.h,
            ..Default::default()
        };
        total + 1
    ];
    for (i, &id) in labels.iter().enumerate() {
        if id == 0 {
            continue;
        }
        let a = &mut sums[id as usize];
        let (x, y) = (i % f.w, i / f.w);
        a.n += 1;
        a.x += x as f64;
        a.y += y as f64;
        a.xx += (x * x) as f64;
        a.yy += (y * y) as f64;
        a.xy += (x * y) as f64;
        a.light += gray[i] as f64 / if f.bits == 16 { 257. } else { 1. };
        a.xmin = a.xmin.min(x);
        a.xmax = a.xmax.max(x);
        a.ymin = a.ymin.min(y);
        a.ymax = a.ymax.max(y);
        a.border |= edge(i, f.w, labels.len());
    }
    let mut keep = vec![false; total + 1];
    let mut particles = vec![];
    let mut histogram = [0; 10];
    for (id, a) in sums.iter().enumerate().skip(1) {
        if a.n == 0 {
            continue;
        }
        let n = a.n as f64;
        let d = 2. * (n / PI).sqrt() * scale;
        if d < s.min_um || d > s.max_um || (s.drop_border && a.border) || a.is_bar() {
            continue;
        }
        keep[id] = true;
        let bin = ((d - s.min_um) / (s.max_um - s.min_um) * 10.) as usize;
        histogram[bin.min(9)] += 1;
        particles.push(Particle {
            shape: Default::default(),
            mask_index: id - 1,
            area_px: a.n,
            diameter_um: d,
            area_um2: n * scale.powi(2),
            center_xy: [a.x / n, a.y / n],
            touches_border: a.border,
        });
    }

    let mut index = vec![usize::MAX; total + 1];
    let mut outlines = Vec::with_capacity(particles.len());
    for (k, p) in particles.iter().enumerate() {
        index[p.mask_index + 1] = k;
        outlines.push(crate::shape::Outline::default());
    }
    for (i, &id) in labels.iter().enumerate() {
        let k = index[id as usize];
        if k == usize::MAX {
            continue;
        }
        let x = i % f.w;
        outlines[k].add(
            x,
            i / f.w,
            x == 0 || labels[i - 1] != id,
            x + 1 == f.w || labels[i + 1] != id,
            i < f.w || labels[i - f.w] != id,
        );
    }
    for (p, o) in particles.iter_mut().zip(outlines) {
        let a = &sums[p.mask_index + 1];
        let [x, y] = p.center_xy;
        let n = a.n as f64;
        p.shape = o.measure(
            n,
            scale,
            a.xx / n - x * x,
            a.yy / n - y * y,
            a.xy / n - x * y,
        );
    }
    drop(index);
    let component_count = sums.iter().filter(|a| a.n > 0).count();
    drop(sums);
    let mut ds: Vec<_> = particles.iter().map(|p| p.diameter_um).collect();
    ds.sort_unstable_by(f64::total_cmp);
    let mean_um = (!ds.is_empty()).then(|| ds.iter().sum::<f64>() / ds.len() as f64);
    let d10_d50_d90_um = mean_um.map(|_| {
        [0.1, 0.5, 0.9].map(|q| {
            let t = q * (ds.len() - 1) as f64;
            let a = ds[t as usize];
            a + (ds[t.ceil() as usize] - a) * t.fract()
        })
    });
    let report = Report {
        settings: s,
        threshold,
        scale,
        total: component_count,
        particles,
        mean_um,
        d10_d50_d90_um,
        histogram,
    };
    let edges = crate::boundary::edges(&labels, f.w, &keep);
    Analysis {
        width: f.w,
        spatial: Default::default(),
        edges,
        report,
        labels,
        gray,
    }
}

impl Analysis {
    pub fn spatial(&self) -> &crate::spatial::Spatial {
        self.spatial.get_or_init(|| {
            let points: Vec<_> = self
                .report
                .particles
                .iter()
                .map(|p| (p.mask_index + 1, p.center_xy))
                .collect();
            crate::spatial::analyze(self.width, &self.labels, &points, self.report.scale)
        })
    }

    pub fn overlay(&self, f: &Frame) -> Vec<u8> {
        let mut overlay = f.rgb.clone();
        for (pixel, &e) in overlay.as_chunks_mut::<3>().0.iter_mut().zip(&self.edges) {
            if e == 1 {
                *pixel = [28, 238, 177]
            } else if e == 2 {
                *pixel = [255, 175, 45]
            }
        }
        overlay
    }
}

impl Report {
    pub fn csv(&self, out: impl std::io::Write, panel: usize) -> std::io::Result<()> {
        use std::io::{BufWriter, Write};
        let mut writer = BufWriter::new(out);
        writeln!(writer,"panel_index,mask_index,area_px,area_um2,equivalent_diameter_um,centroid_x_px,centroid_y_px,touches_border,um_per_px,threshold,perimeter_um,max_feret_um,min_feret_um,aspect_ratio,circularity,solidity,eccentricity,angle_deg,major_um,minor_um")?;
        for p in &self.particles {
            writeln!(
                writer,
                "{panel},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",
                p.mask_index,
                p.area_px,
                p.area_um2,
                p.diameter_um,
                p.center_xy[0],
                p.center_xy[1],
                p.touches_border,
                self.scale,
                self.threshold,
                p.shape.perimeter_um,
                p.shape.max_feret_um,
                p.shape.min_feret_um,
                p.shape.aspect_ratio,
                p.shape.circularity,
                p.shape.solidity,
                p.shape.eccentricity,
                p.shape.angle_deg.map(|x| x.to_string()).unwrap_or_default(),
                p.shape.major_um,
                p.shape.minor_um
            )?;
        }
        writer.flush()
    }
}

impl Settings {
    pub fn valid_mode(&self) -> bool {
        (!self.conservative || (self.geodesic && self.split))
            && (self.background == 0 || (!self.adaptive && (4..=512).contains(&self.background)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn touching_disks_and_no_split() {
        let mask: Vec<_> = (0..13000i32)
            .map(|i| {
                let (x, y) = (i % 130, i / 130);
                ((x - 42).pow(2).min((x - 86).pow(2)) + (y - 50).pow(2) <= 625) as u8
            })
            .collect();
        assert_eq!(segment(mask.clone(), 130, false).1, 1);
        let (labels, n) = segment(mask, 130, true);
        assert_eq!(n, 2);
        for id in 1..=2 {
            assert_eq!(labels.iter().filter(|&&i| i == id).count(), 1900);
        }
    }
    #[test]
    fn solid_bbox_has_no_interior_background() {
        let (labels, n) = segment(vec![1; 1600], 40, true);
        assert_eq!(n, 1);
        assert!(labels.iter().all(|&v| v == 1));
    }
    #[test]
    fn calibration_and_empty_results() {
        let mut f = Frame {
            w: 100,
            h: 100,
            gray: vec![20; 10000],
            rgb: vec![20; 30000],
            bits: 8,
        };
        for y in 30..50 {
            f.gray[y * 100 + 20..y * 100 + 40].fill(180);
        }
        let s = Settings::default();
        let a = analyze(&f, None, 0.1, s).unwrap();
        let b = analyze(&f, None, 0.2, s).unwrap();
        assert_eq!(a.labels, b.labels);
        assert_eq!(a.report.particles.len(), 1);
        let p = &a.report.particles[0];
        assert_eq!(p.center_xy, [29.5, 39.5]);
        assert_eq!(a.report.d10_d50_d90_um, Some([p.diameter_um; 3]));
        assert_eq!(a.report.histogram.iter().sum::<usize>(), 1);
        assert_eq!(b.report.particles[0].diameter_um, 2. * p.diameter_um);
        assert_eq!(b.report.particles[0].area_um2, 4. * p.area_um2);
        let empty = analyze(&f, None, 0.1, Settings { min_um: 15., ..s }).unwrap();
        assert!(empty.report.mean_um.is_none() && empty.report.d10_d50_d90_um.is_none());
        assert!(analyze(&f, None, f64::NAN, s).is_err());
        assert!(analyze(&f, Some(&[0]), 0.1, s).is_err());
        f.bits = 16;
        // Both levels share one high byte. An 8-bit conversion would erase the particle.
        for x in &mut f.gray {
            *x += 32768;
        }
        let native = analyze(&f, None, 0.1, s).unwrap();
        assert!(native.report.threshold > 32768);
        assert_eq!(native.report.particles.len(), 1);
    }
    #[test]
    fn enhanced_removes_mask_after_thresholding() {
        let mut f = Frame {
            w: 100,
            h: 100,
            gray: vec![210; 10000],
            rgb: vec![210; 30000],
            bits: 8,
        };
        for y in 0..100 {
            f.gray[y * 100..y * 100 + 20].fill(10);
        }
        let mut mask = vec![0; 10000];
        mask[4000..6000].fill(1);
        let a = analyze(
            &f,
            Some(&mask),
            0.1,
            Settings {
                geodesic: true,
                ..Default::default()
            },
        )
        .unwrap();
        assert!(a.labels[4000..6000].iter().all(|&id| id == 0));
        assert!(a.labels.iter().any(|&id| id > 0));
    }
    #[test]
    fn holes_and_image_edges() {
        let mut gray = vec![20; 10000];
        for y in 10..90 {
            gray[y * 100 + 10..y * 100 + 90].fill(180);
        }
        for y in 20..26 {
            gray[y * 100 + 20..y * 100 + 26].fill(20);
        }
        for y in 40..70 {
            gray[y * 100 + 40..y * 100 + 30 + 40].fill(20);
        }
        let (mask, _) = binary(&gray, 100, Settings::default(), 8).unwrap();
        assert_eq!(mask[2222], 1);
        assert_eq!(mask[5050], 0);
        assert_eq!(mask[0], 0);
    }
}
