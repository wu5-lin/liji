use serde::Serialize;
#[derive(Serialize, Debug)]
pub struct Neighbor {
    pub id: usize,
    pub nearest: Option<usize>,
    pub distance: Option<f64>,
}

type Site = (usize, [f64; 2]);
// Flat, balanced k-d tree. Ties use the smallest original label.
fn build(points: &mut [Site], axis: usize) {
    if points.len() < 2 {
        return;
    }
    let (left, _, right) = points.select_nth_unstable_by(points.len() / 2, |a, b| {
        a.1[axis].total_cmp(&b.1[axis]).then(a.0.cmp(&b.0))
    });
    build(left, 1 - axis);
    build(right, 1 - axis);
}
fn query(tree: &[Site], axis: usize, target: Site, best: &mut (f64, usize)) {
    if tree.is_empty() {
        return;
    }
    let mid = tree.len() / 2;
    let (id, p) = tree[mid];
    let diff = target.1[axis] - p[axis];
    if target.0 != id {
        let d = (target.1[0] - p[0]).powi(2) + (target.1[1] - p[1]).powi(2);
        if (d, id) < *best {
            *best = (d, id);
        }
    }
    let (a, b) = (&tree[..mid], &tree[mid + 1..]);
    let (near, far) = if diff < 0. { (a, b) } else { (b, a) };
    query(near, 1 - axis, target, best);
    if diff * diff <= best.0 {
        query(far, 1 - axis, target, best);
    }
}
pub fn neighbors(points: &[Site], scale: f64) -> Vec<Neighbor> {
    let mut tree = points.to_vec();
    build(&mut tree, 0);
    points
        .iter()
        .map(|&p| {
            let mut best = (f64::INFINITY, usize::MAX);
            query(&tree, 0, p, &mut best);
            let nearest = best.0.is_finite().then_some(best.1);
            Neighbor {
                id: p.0,
                nearest,
                distance: nearest.map(|_| best.0.sqrt() * scale),
            }
        })
        .collect()
}

#[derive(Serialize)]
pub struct Spatial {
    pub rdf: Vec<(f64, f64, usize, f64)>,
    pub neighbors: Vec<Neighbor>,
    pub roots: Vec<usize>,
    pub sizes: Vec<usize>,
    pub edges: Vec<(usize, usize, f64)>,
    pub groups: usize,
    pub grid: [usize; 16],
    pub mean_distance: Option<f64>,
    pub median_distance: Option<f64>,
    pub clustered: usize,
    pub gaps: Vec<(usize, usize)>,
    pub near_groups: usize,
    pub near_count: usize,
    pub near_sizes: Vec<usize>,
    pub near_roots: Vec<usize>,
}
fn root(parent: &mut [usize], mut a: usize) -> usize {
    while parent[a] != a {
        parent[a] = parent[parent[a]];
        a = parent[a];
    }
    a
}
/// Points use positive image labels. Labels absent from points are ignored.
pub fn analyze(width: usize, labels: &[u32], points: &[Site], scale: f64) -> Spatial {
    use std::collections::{BTreeMap, HashMap};
    let map: HashMap<_, _> = points.iter().enumerate().map(|(i, p)| (p.0, i)).collect();
    let mut links = BTreeMap::new();
    let mut gaps = std::collections::BTreeSet::new();
    let mut parent: Vec<_> = (0..points.len()).collect();
    for (i, &v) in labels.iter().enumerate() {
        if v == 0 {
            continue;
        }
        let right = if (i + 1) % width != 0 {
            labels[i + 1]
        } else {
            0
        };
        let below = labels.get(i + width).copied().unwrap_or(0);
        // Bridge only a single axial background pixel, never a discarded instance.
        for (mid, offset) in [(right, 1), (below, width)] {
            if mid != 0 || (offset == 1 && width > 1 && i % width + 2 >= width) {
                continue;
            }
            let Some(&u) = labels.get(i + 2 * offset) else {
                continue;
            };
            if u != 0
                && u != v
                && map.contains_key(&(u as usize))
                && map.contains_key(&(v as usize))
            {
                gaps.insert((v.min(u) as usize, v.max(u) as usize));
            }
        }
        for u in [right, below] {
            if u == 0 || u == v {
                continue;
            }
            let key = (u.min(v) as usize, u.max(v) as usize);
            let (Some(&a), Some(&b)) = (map.get(&key.0), map.get(&key.1)) else {
                continue;
            };
            *links.entry(key).or_insert(0usize) += 1;
            let a = root(&mut parent, a);
            let b = root(&mut parent, b);
            parent[b.max(a)] = a.min(b);
        }
    }
    let mut counts = vec![0; points.len()];
    let mut grid = [0; 16];
    let mut roots = Vec::new();
    let h = labels.len() / width;
    for (i, &(_, [x, y])) in points.iter().enumerate() {
        let r = root(&mut parent, i);
        counts[r] += 1;
        roots.push(points[r].0);
        let col = (((x + 0.5) * 4. / width as f64) as usize).min(3);
        let row = (((y + 0.5) * 4. / h as f64) as usize).min(3);
        grid[row * 4 + col] += 1;
    }
    let sizes: Vec<_> = parent.iter().map(|&i| counts[i]).collect();
    let groups = counts.iter().filter(|&&v| v > 1).count();
    let clustered = sizes.iter().filter(|&&v| v > 1).count();
    gaps.retain(|pair| !links.contains_key(pair));
    for &(i, j) in &gaps {
        let a = root(&mut parent, map[&i]);
        let b = root(&mut parent, map[&j]);
        parent[b.max(a)] = a.min(b);
    }
    counts.fill(0);
    for i in 0..points.len() {
        let r = root(&mut parent, i);
        counts[r] += 1;
    }
    let near_roots = parent.iter().map(|&r| points[r].0).collect();
    let near_sizes = parent.iter().map(|&r| counts[r]).collect();
    let near_groups = counts.iter().filter(|&&n| n > 1).count();
    let near_count = counts.iter().filter(|&&n| n > 1).sum();
    let edges = links
        .into_iter()
        .map(|((a, b), n)| (a, b, n as f64 * scale))
        .collect();
    let neighbors = neighbors(points, scale);
    let mut ds: Vec<_> = neighbors.iter().filter_map(|n| n.distance).collect();
    ds.sort_unstable_by(f64::total_cmp);
    let n = ds.len();
    let mean_distance = (n > 0).then(|| ds.iter().sum::<f64>() / n as f64);
    let median_distance = (n > 0).then(|| (ds[n / 2] + ds[(n - 1) / 2]) / 2.);
    Spatial {
        rdf: radial(points, width as f64, h as f64, scale),
        neighbors,
        roots,
        sizes,
        groups,
        grid,
        edges,
        mean_distance,
        median_distance,
        clustered,
        gaps: gaps.into_iter().collect(),
        near_roots,
        near_sizes,
        near_groups,
        near_count,
    }
}
/// Rectangular translation correction. Each unordered pair contributes twice.
fn radial(points: &[Site], w: f64, h: f64, scale: f64) -> Vec<(f64, f64, usize, f64)> {
    let n = points.len();
    if !(2..=6000).contains(&n) {
        return vec![];
    }
    let step = w.min(h) / 40.;
    let mut bins = [(0usize, 0.); 20];
    for (i, &(_, [x, y])) in points.iter().enumerate() {
        for &(_, [u, v]) in &points[..i] {
            let dx = (u - x).abs();
            let dy = (v - y).abs();
            let k = ((dx * dx + dy * dy).sqrt() / step) as usize;
            if let Some((count, sum)) = bins.get_mut(k) {
                *count += 1;
                *sum += 2. / ((w - dx) * (h - dy));
            }
        }
    }
    bins.into_iter()
        .enumerate()
        .map(|(i, (count, sum))| {
            let lo = step * i as f64;
            let hi = step * (i + 1) as f64;
            let g = sum * (w * h).powi(2)
                / ((n * (n - 1)) as f64 * std::f64::consts::PI * (hi * hi - lo * lo));
            (lo * scale, hi * scale, count, g)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn calibrated_neighbors() {
        let p = [(9, [0., 0.]), (3, [3., 4.]), (1, [-3., 4.]), (5, [3., 5.])];
        let rows = neighbors(&p, 0.25);
        assert_eq!(rows.len(), 4);
        assert_eq!(rows[0].nearest, Some(1));
        assert_eq!(rows[0].distance, Some(1.25));
        assert_eq!(rows[1].nearest, Some(5));
        assert_eq!(rows[1].distance, Some(0.25));
        assert_eq!(neighbors(&p[..1], 1.)[0].distance, None);
    }
    #[test]
    fn shared_edges_exclude_corners_and_filtered_labels() {
        let labels = [1, 2, 3, 0, 1, 2, 0, 4, 0, 5, 0, 0];
        let points = [(1, [0., 0.5]), (2, [1., 0.5]), (3, [2., 0.]), (4, [3., 1.])];
        let s = analyze(4, &labels, &points, 0.5);
        assert_eq!(s.edges, vec![(1, 2, 1.), (2, 3, 0.5)]);
        assert_eq!(s.sizes, [3, 3, 3, 1]);
        assert_eq!(s.groups, 1);
        assert_eq!(s.grid.iter().sum::<usize>(), 4);
    }

    #[test]
    fn separated_by_single_background_pixel() {
        let pts = [(1, [0., 0.]), (2, [2., 0.]), (3, [3., 0.]), (4, [6., 0.])];
        let s = analyze(7, &[1, 0, 2, 3, 0, 0, 4], &pts, 1.);
        assert_eq!(s.sizes, [1, 2, 2, 1]);
        assert_eq!(s.near_sizes, [3, 3, 3, 1]);
        assert_eq!(s.gaps, [(1, 2)]);
        assert_eq!(s.near_groups, 1);
        assert_eq!(s.near_count, 3);
    }
}

#[test]
fn radial_pair() {
    let s = analyze(40, &[0; 1600], &[(1, [10., 10.]), (2, [13., 14.])], 0.5);
    assert_eq!(s.rdf.len(), 20);
    let (lo, hi, n, g) = s.rdf[5];
    assert_eq!((lo, hi, n), (2.5, 3., 1));
    assert!((g - 1600_f64.powi(2) / (37. * 36. * 11. * std::f64::consts::PI)).abs() < 1e-10);
    assert!(analyze(1, &[1], &[(1, [0., 0.])], 1.).rdf.is_empty());
}
