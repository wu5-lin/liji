//! Optional illumination compensation and evidence-based geodesic region merging.
use crate::roi::otsu;
use std::collections::BTreeMap;

/// Sliding box mean using two column accumulators. Ignore excluded annotations.
pub(crate) fn level(
    gray: &[u16],
    w: usize,
    bits: u8,
    blocked: Option<&[u8]>,
    dark: bool,
    r: usize,
    offset: i32,
) -> Result<(Vec<u8>, i32), &'static str> {
    let h = gray.len() / w;
    let valid = |i: usize| blocked.is_none_or(|m| m[i] == 0);
    let mut sums = vec![0i64; w];
    let mut counts = vec![0i64; w];
    let mut residual = vec![0u16; gray.len()];
    let mut hist = vec![0usize; 1 << bits];
    let mut count = 0;
    for y in 0..h {
        let mut row = |j: usize, sign: i64| {
            for x in 0..w {
                let i = j * w + x;
                if valid(i) {
                    sums[x] += sign * i64::from(gray[i]);
                    counts[x] += sign;
                }
            }
        };
        if y == 0 {
            for j in 0..=r.min(h - 1) {
                row(j, 1);
            }
        } else {
            if y > r {
                row(y - r - 1, -1);
            }
            if y + r < h {
                row(y + r, 1);
            }
        }
        let mut sum = 0;
        let mut n = 0;
        for x in 0..w {
            if x == 0 {
                for j in 0..=r.min(w - 1) {
                    sum += sums[j];
                    n += counts[j];
                }
            } else {
                if x > r {
                    sum -= sums[x - r - 1];
                    n -= counts[x - r - 1];
                }
                if x + r < w {
                    sum += sums[x + r];
                    n += counts[x + r];
                }
            }
            let i = y * w + x;
            if valid(i) {
                let diff = i64::from(gray[i]) - (sum + n / 2) / n;
                let v = (if dark { -diff } else { diff }).max(0) as u16;
                residual[i] = v;
                hist[v as usize] += 1;
                count += 1;
            }
        }
    }
    let threshold =
        (otsu(&hist, count).map_err(|_| "No contrast / 无有效局部对比度")? as i32 + offset).max(0);
    Ok((
        residual
            .into_iter()
            .map(|x| u8::from(i32::from(x) > threshold))
            .collect(),
        threshold,
    ))
}

#[derive(Default)]
struct Contact {
    neck: f32,
    gradient: u64,
    count: u64,
}
fn root(p: &mut [usize], mut i: usize) -> usize {
    while p[i] != i {
        p[i] = p[p[i]];
        i = p[i];
    }
    i
}
/// Merge adjacent basins only if the connecting neck is broad and the seam is weak.
pub(crate) fn consolidate(labels: &mut [u32], d: &[f32], gray: &[u16], w: usize, bits: u8) {
    let len = labels.iter().copied().max().unwrap_or(0) as usize + 1;

    let mut peaks = vec![0f32; len];
    let mut links = BTreeMap::new();
    for (i, &a) in labels.iter().enumerate() {
        if a == 0 {
            continue;
        }
        peaks[a as usize] = peaks[a as usize].max(d[i]);
        // The component supplied by segment_impl has a one-pixel background frame.
        for j in [i + 1, i + w] {
            let b = labels[j];
            if b == 0 || b == a {
                continue;
            }
            let c = links
                .entry((a.min(b) as usize, a.max(b) as usize))
                .or_insert_with(Contact::default);
            c.neck = c.neck.max(d[i].min(d[j]));
            c.gradient += u64::from(gray[i].abs_diff(gray[j]));
            c.count += 1;
        }
    }
    let mut parent: Vec<_> = (0..len).collect();
    for ((a, b), c) in links {
        if c.neck >= 0.82 * peaks[a].min(peaks[b])
            && c.gradient < 12 * c.count * if bits == 16 { 257 } else { 1 }
        {
            let x = root(&mut parent, a);
            let y = root(&mut parent, b);
            parent[x.max(y)] = x.min(y);
        }
    }
    let mut compact = vec![0u32; len];
    let mut next = 0;
    for i in 1..len {
        let j = root(&mut parent, i);
        if j == i {
            next += 1;
        }
        compact[i] = if j == i { next } else { compact[j] };
    }
    for v in labels {
        *v = compact[*v as usize];
    }
}
