//! SEM detection operates on display luminance. Crops retain native samples.
use crate::Frame;
use serde::Serialize;
pub type Bounds = [usize; 4]; // row start/end, column start/end (exclusive)
type Span = (usize, usize);

fn runs(bits: impl Iterator<Item = bool>) -> Vec<Span> {
    let mut spans = Vec::new();
    let mut start = None;
    for (i, on) in bits.chain([false]).enumerate() {
        if on {
            start.get_or_insert(i);
        } else if let Some(a) = start.take() {
            spans.push((a, i));
        }
    }
    spans
}

fn longest(spans: Vec<Span>) -> Option<Span> {
    spans.into_iter().rev().max_by_key(|&(a, b)| b - a)
}

fn bands(counts: &[[usize; 2]], length: usize, white: bool) -> Vec<Span> {
    let total = counts.len();
    if white {
        return match longest(runs(counts.iter().map(|v| v[0] * 2 > length))) {
            None => vec![(0, total)],
            Some((a, b)) => vec![(0, a), (b, total)],
        };
    }
    let mut out = vec![];
    let mut last = 0;
    for (a, b) in runs(counts.iter().map(|v| v[1] * 10 >= length * 9)) {
        if b - a >= 2 {
            if a - last >= 200 {
                out.push((last, a));
            }
            last = b;
        }
    }
    if total - last >= 200 {
        out.push((last, total));
    }
    if out.is_empty() {
        out.push((0, total));
    }
    out
}

impl Frame {
    fn display_gray(&self, i: usize) -> u8 {
        if self.bits == 16 {
            self.rgb[3 * i]
        } else {
            self.gray[i] as u8
        }
    }
    pub fn bounds(&self) -> Bounds {
        [0, self.h, 0, self.w]
    }
    pub fn split(&self) -> Vec<Bounds> {
        let mut rows = vec![[0; 2]; self.h];
        let mut cols = vec![[0; 2]; self.w];
        for (y, row) in rows.iter_mut().enumerate() {
            for (x, col) in cols.iter_mut().enumerate() {
                let v = self.display_gray(y * self.w + x);
                if v > 235 {
                    row[0] += 1;
                    col[0] += 1;
                }
                if v < 60 {
                    row[1] += 1;
                    col[1] += 1;
                }
            }
        }
        for white in [true, false] {
            let xs = bands(&cols, self.h, white);
            let mut boxes = vec![];
            for (a, b) in bands(&rows, self.w, white) {
                for &(c, d) in &xs {
                    if !white || (b - a >= 120 && d - c >= 120) {
                        boxes.push([a, b, c, d]);
                    }
                }
            }
            if !white || boxes.len() >= 2 {
                return boxes;
            }
        }
        unreachable!()
    }
    pub fn crop(&self, [a, b, c, d]: Bounds) -> Frame {
        let (w, h) = (d - c, b - a);
        let mut gray = Vec::with_capacity(w * h);
        let mut rgb = Vec::with_capacity(w * h * 3);
        for y in a..b {
            let start = y * self.w + c;
            gray.extend_from_slice(&self.gray[start..start + w]);
            rgb.extend_from_slice(&self.rgb[start * 3..(start + w) * 3]);
        }
        Frame {
            w,
            h,
            gray,
            rgb,
            bits: self.bits,
        }
    }
    pub fn bar(&self) -> Option<Bar> {
        let mut best = None;
        let mut max = 79;
        for y in (self.h as f64 * 0.55) as usize..self.h {
            if let Some((a, b)) = longest(runs(
                (0..self.w).map(|x| self.display_gray(y * self.w + x) > 232),
            )) {
                if b - a > max {
                    max = b - a;
                    best = Some((y, a, b));
                }
            }
        }
        let (row, a, b) = best?;
        let (start, end) = (a.saturating_sub(45), (b + 45).min(self.w));
        let (top, bottom) = (row.saturating_sub(3), (row + 17).min(self.h));
        let p: Vec<f64> = (start..end)
            .map(|x| {
                let sum: u64 = (top..bottom)
                    .map(|y| self.display_gray(y * self.w + x) as u64)
                    .sum();
                sum as f64 / (bottom - top) as f64
            })
            .collect();
        let n = p.len();
        let mut edges = [&p[..25], &p[n - 25..]].concat();
        edges.sort_unstable_by(f64::total_cmp);
        let base = (edges[24] + edges[25]) / 2.;
        let mut plateau = p[(a - start).saturating_sub(10)..(b - start + 10).min(n)].to_vec();
        plateau.sort_unstable_by(f64::total_cmp);
        let k = (plateau.len() - 1) * 3;
        let lo = plateau[k / 4];
        let hi = plateau[k.div_ceil(4)];
        let peak = lo + (hi - lo) * (k % 4) as f64 / 4.;
        if peak - base < 40. {
            return None;
        }
        let half = base + (peak - base) * 0.5;
        let mut l = (a - start).checked_sub(1)?;
        let mut r = b - start;
        while l > 0 && p[l] > half {
            l -= 1;
        }
        while r < n && p[r] > half {
            r += 1;
        }
        // Never extrapolate an edge if the half-height crossing is not bracketed.
        if r >= n || p[l] > half || p[l + 1] <= half || p[r - 1] <= half {
            return None;
        }
        let left = l as f64 + (half - p[l]) / (p[l + 1] - p[l]);
        let legacy = l as f64 + (p[l + 1] - half) / (p[l + 1] - p[l]);
        let right = (r - 1) as f64 + (half - p[r - 1]) / (p[r] - p[r - 1]);
        let make = |x| Edge {
            left: start as f64 + x,
            right: start as f64 + right,
            width_px: right - x,
        };
        Some(Bar {
            row,
            corrected: make(left),
            legacy: make(legacy),
        })
    }
}

#[derive(Clone, Copy, Serialize, Debug)]
pub struct Edge {
    pub left: f64,
    pub right: f64,
    pub width_px: f64,
}
#[derive(Clone, Copy, Serialize, Debug)]
pub struct Bar {
    pub row: usize,
    pub corrected: Edge,
    pub legacy: Edge,
}
impl Bar {
    pub fn edge(self, legacy: bool) -> Edge {
        if legacy {
            self.legacy
        } else {
            self.corrected
        }
    }
    pub fn scale(self, um: f64, legacy: bool) -> Option<f64> {
        let s = um / self.edge(legacy).width_px;
        (s > 0. && s.is_finite()).then_some(s)
    }
    pub fn mask(self, f: &Frame, legacy: bool) -> Vec<u8> {
        let e = self.edge(legacy);
        let mut mask = vec![0; f.w * f.h];
        mask[..(f.h as f64 * 0.16) as usize * f.w].fill(1);
        let x0 = (e.left as usize).saturating_sub(40);
        let x1 = (e.right as usize + 40).min(f.w);
        for y in self.row.saturating_sub(75)..(self.row + 30).min(f.h) {
            mask[y * f.w + x0..y * f.w + x1].fill(1);
        }
        mask
    }
}

impl Frame {
    pub fn save_png(&self, path: &std::path::Path) -> image::ImageResult<()> {
        self.write_png(std::fs::File::create_new(path)?)
    }
    pub fn write_png(&self, file: impl std::io::Write) -> image::ImageResult<()> {
        use image::{codecs::png::PngEncoder, ExtendedColorType, ImageEncoder};
        let encoder = PngEncoder::new(file);
        let bytes;
        let (pixels, kind) = if self.bits == 16 {
            bytes = self
                .gray
                .iter()
                .flat_map(|v| v.to_ne_bytes())
                .collect::<Vec<_>>();
            (&bytes, ExtendedColorType::L16)
        } else {
            (&self.rgb, ExtendedColorType::Rgb8)
        };
        encoder.write_image(pixels, self.w as u32, self.h as u32, kind)
    }
}
