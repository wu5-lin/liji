//! Padded distance markers and gradient-weighted multi-source geodesic growth.
use crate::split::markers;
use std::{cmp::Reverse, collections::BinaryHeap};
pub(crate) fn partition(
    mask: &[u8],
    gray: &[u16],
    w: usize,
    n: usize,
    bits: u8,
    conservative: bool,
) -> Option<Vec<u32>> {
    let (peaks, depth) = markers(mask, w, n, conservative);
    if peaks.len() < 2 {
        return None;
    }
    let mut labels = vec![0; mask.len()];
    let mut cost = vec![u64::MAX; mask.len()];
    let mut heap = BinaryHeap::new();
    for (k, i) in peaks.iter().copied().enumerate() {
        labels[i] = k as u32 + 1;
        cost[i] = 0;
        heap.push(Reverse((0u64, i)));
    }
    // All foreground is surrounded by a one-pixel zero halo.
    while let Some(Reverse((d, i))) = heap.pop() {
        if cost[i] != d {
            continue;
        }
        for (j, step) in [
            (i - w, 10),
            (i - 1, 10),
            (i + 1, 10),
            (i + w, 10),
            (i - w - 1, 14),
            (i - w + 1, 14),
            (i + w - 1, 14),
            (i + w + 1, 14),
        ] {
            if mask[j] == 0 {
                continue;
            }
            let gradient = gray[i].abs_diff(gray[j]) as u64;
            let next = d + step * (if bits == 16 { 257 } else { 1 }) + gradient * 3;
            if next < cost[j] {
                cost[j] = next;
                labels[j] = labels[i];
                heap.push(Reverse((next, j)));
            }
        }
    }
    let mut sizes = vec![0usize; peaks.len() + 1];
    for &v in &labels {
        sizes[v as usize] += 1;
    }
    if sizes[1..].iter().any(|&x| x < 8) || sizes[1..].iter().sum::<usize>() != n {
        return None;
    }
    if conservative {
        crate::refine::consolidate(&mut labels, &depth, gray, w, bits);
    }
    Some(labels)
}
/// 0 background or interior, 1 exposed edge, 2 interface between retained objects.
pub fn edges(labels: &[u32], w: usize, keep: &[bool]) -> Vec<u8> {
    let mut out = vec![0; labels.len()];
    for (i, &id) in labels.iter().enumerate() {
        if id == 0 || !keep[id as usize] {
            continue;
        }
        let x = i % w;
        let mut class = u8::from(x == 0 || x + 1 == w || i < w || i + w >= labels.len());
        for j in [
            (x > 0).then(|| i - 1),
            (x + 1 < w).then_some(i + 1),
            i.checked_sub(w),
            (i + w < labels.len()).then_some(i + w),
        ]
        .into_iter()
        .flatten()
        {
            let other = labels[j];
            if other != id {
                class = class.max(if other != 0 && keep[other as usize] {
                    2
                } else {
                    1
                });
            }
        }
        out[i] = class;
    }
    out
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn two_lobes_conserve_foreground() {
        let mut mask = vec![0; 80 * 48];
        for y in 1..47i32 {
            for x in 1..79i32 {
                if [24, 54]
                    .iter()
                    .any(|c| (x - c).pow(2) + (y - 24).pow(2) <= 18 * 18)
                {
                    mask[(y * 80 + x) as usize] = 1;
                }
            }
        }
        let gray = mask.iter().map(|&x| x as u16 * 150).collect::<Vec<_>>();
        let labels = partition(
            &mask,
            &gray,
            80,
            mask.iter().filter(|&&v| v != 0).count(),
            8,
            false,
        )
        .unwrap();
        assert_eq!(labels.iter().max(), Some(&2));
        assert!(labels
            .iter()
            .zip(&mask)
            .all(|(&l, &m)| (l != 0) == (m != 0)));
        let map = edges(&labels, 80, &[false, true, true]);
        assert!(map.contains(&2) && map.contains(&1));
        assert!(!edges(&labels, 80, &[false, true, false]).contains(&2));
    }
}
