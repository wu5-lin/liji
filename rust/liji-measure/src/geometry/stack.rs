use super::*;
type Peak = (f64, bool);
fn profile(f: &Frame, a: Point, b: Point) -> Option<Vec<Peak>> {
    if [a, b]
        .iter()
        .any(|&[x, y]| x < 0.5 || y < 0.5 || x > f.w as f64 - 0.5 || y > f.h as f64 - 0.5)
    {
        return None;
    }
    let len = distance(a, b);
    let n = (2. * len).ceil() as usize;
    let point = |i: usize| {
        [
            a[0] + (b[0] - a[0]) * i as f64 / n as f64,
            a[1] + (b[1] - a[1]) * i as f64 / n as f64,
        ]
    };
    let xs: Vec<_> = (0..=n).map(|i| sample(f, point(i))).collect();
    let grad: Vec<_> = xs.windows(2).map(|p| p[1] - p[0]).collect();
    let abs: Vec<_> = grad.iter().map(|g| g.abs()).collect();
    let max = abs.iter().copied().fold(0., f64::max);
    if max == 0. {
        return None;
    }
    let cut = (median(&abs) * 5.).max(max * 0.16);
    let mut peaks = Vec::new();
    let mut i = 0;
    while i < n {
        if abs[i] < cut {
            i += 1;
            continue;
        }
        let positive = grad[i] > 0.;
        let (mut mass, mut weighted) = (0., 0.);
        while i < n && abs[i] >= cut && (grad[i] > 0.) == positive {
            weighted += (i as f64 + 0.5) * abs[i];
            mass += abs[i];
            i += 1;
        }
        let d = weighted / mass * len / n as f64;
        if d < 2.
            || d > len - 2.
            || peaks.last().is_some_and(|p: &Peak| d - p.0 < 3.)
            || peaks.len() >= 65
        {
            return None;
        }
        peaks.push((d, positive));
    }
    (peaks.len() >= 3).then_some(peaks)
}
pub(super) fn read(q: &Query, f: &Frame, scale: Option<f64>) -> Result<Reading> {
    let &[a, b, c] = q.points.as_slice() else {
        return Err("point count");
    };
    let len = distance(a, b);
    let factor = scale.unwrap_or(1.);
    if !len.is_finite()
        || len < 10.
        || !(1. ..=999.).contains(&q.spacing)
        || !(factor > 0. && (factor * len).is_finite())
        || [a, b, c]
            .iter()
            .any(|&[x, y]| !(x >= 0. && x <= f.w as f64 && y >= 0. && y <= f.h as f64))
    {
        return Err("invalid scan");
    }
    let axis = [(b[0] - a[0]) / len, (b[1] - a[1]) / len];
    let t = [-axis[1], axis[0]];
    let span = dot(sub(c, a), t);
    let steps = (span.abs() / q.spacing).floor() as usize;
    if !(1..=4095).contains(&steps) || len * (steps + 1) as f64 > 2_000_000. {
        return Err("scan range");
    }
    let first = profile(f, a, b).ok_or("ambiguous")?;
    let layers = first.len() - 1;
    let mut sections = Vec::new();
    let mut totals = vec![];
    for j in 0..=steps {
        let shift = j as f64 * q.spacing * span.signum();
        let p = |d: f64| {
            [
                a[0] + t[0] * shift + axis[0] * d,
                a[1] + t[1] * shift + axis[1] * d,
            ]
        };
        let Some(edges) = profile(f, p(0.), p(len)).filter(|v| {
            v.len() == first.len()
                && v.iter()
                    .zip(&first)
                    .all(|(x, y)| x.1 == y.1 && (x.0 - y.0).abs() <= len * 0.2)
        }) else {
            sections.extend(std::iter::repeat_n(None, layers));
            continue;
        };
        for pair in edges.windows(2) {
            sections.push(Some([p(pair[0].0), p(pair[1].0)]));
        }
        totals.push(edges[layers].0 - edges[0].0);
    }
    if totals.len() < 2 {
        return Err("ambiguous");
    }
    Ok(Reading {
        value: totals.iter().sum::<f64>() / totals.len() as f64 * factor,
        sd: Some(deviation(&totals, 1) * factor),
        sections,
    })
}
pub fn layer_count(r: &Reading) -> usize {
    let Some(Some(first)) = r.sections.first() else {
        return 0;
    };
    let mut end = first[1];
    let mut count = 1;
    for pair in &r.sections[1..] {
        let Some([a, b]) = pair else { break };
        if *a != end {
            break;
        }
        count += 1;
        end = *b;
    }
    count
}
