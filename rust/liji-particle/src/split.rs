//! Local distance peaks and two-priority watershed on a binary component.
use std::collections::VecDeque;

pub fn reflect(i: isize, n: usize) -> usize {
    if n == 1 {
        return 0;
    }
    let period = 2 * (n - 1);
    let x = i.rem_euclid(period as isize) as usize;
    x.min(period - x)
}

fn distance(mask: &[u8], w: usize) -> Vec<f32> {
    let stride = w + 4;
    let h = mask.len() / w;
    let mut d = vec![1e10f32; stride * (h + 4)];
    let steps = [
        (1, 1.),
        (stride, 1.),
        (stride - 1, 1.4),
        (stride + 1, 1.4),
        (stride - 2, 2.1969),
        (stride + 2, 2.1969),
        (2 * stride - 1, 2.1969),
        (2 * stride + 1, 2.1969),
    ];
    for (i, &v) in mask.iter().enumerate() {
        let j = (i / w + 2) * stride + i % w + 2;
        if v == 0 {
            d[j] = 0.;
            continue;
        }
        for (k, c) in steps {
            d[j] = d[j].min(d[j - k] + c);
        }
    }
    let mut out = vec![0.; mask.len()];
    for i in (0..mask.len()).rev() {
        let j = (i / w + 2) * stride + i % w + 2;
        if d[j] > 1. {
            for (k, c) in steps {
                d[j] = d[j].min(d[j + k] + c);
            }
        }
        out[i] = d[j];
    }
    out
}

fn smooth(mut data: Vec<f32>, w: usize) -> Vec<f32> {
    let h = data.len() / w;
    // Gaussian sigma 1.5, radius 6. Accumulate symmetric pairs in single precision.
    let kernel: [f64; 7] = std::array::from_fn(|i| (-(i as f64).powi(2) / 4.5).exp());
    let sum = 2. * kernel.iter().sum::<f64>() - 1.;
    let k = kernel.map(|v| (v / sum) as f32);
    let mut tmp = vec![0.; data.len()];
    for (n, m) in [(w, h), (h, w)] {
        let taps: Vec<[(usize, usize); 6]> = (0..n)
            .map(|x| {
                std::array::from_fn(|i| {
                    (
                        reflect(x as isize - i as isize - 1, n),
                        reflect(x as isize + i as isize + 1, n),
                    )
                })
            })
            .collect();
        for (y, row) in data.chunks_exact(n).enumerate() {
            for (x, pairs) in taps.iter().enumerate() {
                let mut v = row[x] * k[0];
                for (i, &(a, b)) in pairs.iter().enumerate() {
                    v += (row[a] + row[b]) * k[i + 1];
                }
                tmp[x * m + y] = v;
            }
        }
        std::mem::swap(&mut data, &mut tmp);
    }
    data
}

pub(crate) fn markers(mask: &[u8], w: usize, area: usize, keep: bool) -> (Vec<usize>, Vec<f32>) {
    if area == mask.len() {
        return (vec![], vec![]);
    }
    let d = distance(mask, w);
    if !d.iter().any(|&x| x >= 4.) {
        return (vec![], vec![]);
    }
    let (raw, smoothed) = if keep {
        let s = smooth(d.clone(), w);
        (d, s)
    } else {
        (vec![], smooth(d, w))
    };
    (seeds(mask, w, area, smoothed), raw)
}
fn seeds(mask: &[u8], w: usize, area: usize, d: Vec<f32>) -> Vec<usize> {
    let h = mask.len() / w;
    let mut values: Vec<_> = d.iter().copied().filter(|&v| v > 2.).collect();
    let radius = (area as f64 / std::f64::consts::PI).sqrt();
    let typical = if values.is_empty() {
        radius
    } else {
        let n = values.len();
        let (lo, v, _) = values.select_nth_unstable_by(n / 2, f32::total_cmp);
        if n % 2 == 1 {
            *v as f64
        } else {
            ((*v + lo.iter().copied().fold(0., f32::max)) / 2.) as f64
        }
    };
    let gap = (radius * 0.5).min(typical.max(4.)).clamp(4., 60.) as usize;
    let cutoff = (0.3 * typical.min(radius)).max(2.) as f32;
    let mut candidates = vec![];
    for (i, &v) in d.iter().enumerate() {
        if mask[i] == 0 || v <= cutoff {
            continue;
        }
        let (x, y) = (i % w, i / w);
        let xs = x.saturating_sub(gap)..(x + gap + 1).min(w);
        let ys = y.saturating_sub(gap)..(y + gap + 1).min(h);
        if (x > 0 && mask[i - 1] != 0 && d[i - 1] > v)
            || (x + 1 < w && mask[i + 1] != 0 && d[i + 1] > v)
        {
            continue;
        }
        if ys.into_iter().all(|r| {
            xs.clone()
                .all(|c| mask[r * w + c] == 0 || d[r * w + c] <= v)
        }) {
            candidates.push(i);
        }
    }
    candidates.sort_by(|&a, &b| d[b].total_cmp(&d[a]));
    let mut used = vec![false; mask.len()];
    candidates.retain(|&i| {
        if used[i] {
            return false;
        }
        let (x, y) = (i % w, i / w);
        for r in y.saturating_sub(gap - 1)..(y + gap).min(h) {
            used[r * w + x.saturating_sub(gap - 1)..r * w + (x + gap).min(w)].fill(true);
        }
        true
    });
    candidates
}

fn neighbors(i: usize, w: usize) -> [usize; 4] {
    [i - 1, i + 1, i - w, i + w]
}

pub fn watershed(mask: &mut [u8], w: usize, area: usize) -> bool {
    let h = mask.len() / w;
    if w < 3 || h < 3 {
        return false;
    }
    let (points, _) = markers(mask, w, area, false);
    if points.len() < 2 {
        return false;
    }
    let mut labels = vec![0i32; mask.len()];
    for (k, i) in points.into_iter().enumerate() {
        labels[i] = k as i32 + 1;
    }
    // Local crop edges are watershed ridges. Only 0 and 255 gradients exist.
    for (i, id) in labels.iter_mut().enumerate() {
        if i < w || i >= w * (h - 1) || i % w == 0 || i % w == w - 1 {
            *id = -1;
        }
    }
    let mut queues = [VecDeque::new(), VecDeque::new()];
    for i in w..mask.len() - w {
        if labels[i] != 0 {
            continue;
        }
        if neighbors(i, w).iter().any(|&j| labels[j] > 0) {
            queues[(mask[i] == 0) as usize].push_back(i);
            labels[i] = -2;
        }
    }
    while let Some(i) = queues[0].pop_front().or_else(|| queues[1].pop_front()) {
        let mut owner = 0;
        for j in neighbors(i, w) {
            let other = labels[j];
            if other > 0 {
                if owner > 0 && owner != other {
                    owner = -1;
                    break;
                }
                owner = other;
            }
        }
        labels[i] = owner;
        if owner <= 0 {
            continue;
        }
        for j in neighbors(i, w) {
            if labels[j] == 0 {
                queues[(mask[i] != mask[j]) as usize].push_back(j);
                labels[j] = -2;
            }
        }
    }
    for (x, id) in mask.iter_mut().zip(labels) {
        if id <= 0 {
            *x = 0;
        }
    }
    true
}
