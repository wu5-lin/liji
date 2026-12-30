use crate::{
    geometry::Point,
    particles::{measure, Analysis},
    roi::{fill, Frame},
};
use serde::Serialize;

#[derive(Default, Clone, Copy, PartialEq, Serialize, serde::Deserialize, Debug)]
pub enum Tool {
    #[default]
    Inspect,
    Exclude,
    Merge,
    Split,
    Add,
    Redraw,
    Transfer,
}
#[derive(Serialize)]
pub struct Change {
    pub tool: Tool,
    pub points: Vec<Point>,
    #[serde(skip)]
    before: Vec<(usize, u32)>,
}

fn near(i: usize, w: usize, h: usize) -> impl Iterator<Item = usize> {
    let (x, y) = (i % w, i / w);
    (y.saturating_sub(1)..=(y + 1).min(h - 1))
        .flat_map(move |r| (x.saturating_sub(1)..=(x + 1).min(w - 1)).map(move |c| r * w + c))
}
fn connected(m: &[u8], v: u8, w: usize) -> bool {
    let Some(first) = m.iter().position(|&x| x == v) else {
        return false;
    };
    let mut used = vec![false; m.len()];
    let mut stack = vec![first];
    used[first] = true;
    let mut n = 0;
    while let Some(i) = stack.pop() {
        n += 1;
        for j in near(i, w, m.len() / w) {
            if !used[j] && m[j] == v {
                used[j] = true;
                stack.push(j);
            }
        }
    }
    n == m.iter().filter(|&&x| x == v).count()
}
fn refresh(f: &Frame, a: &mut Analysis, labels: Vec<u32>) {
    let r = &a.report;
    let total = labels.iter().max().copied().unwrap_or(0) as usize;
    *a = measure(
        f,
        std::mem::take(&mut a.gray),
        labels,
        r.scale,
        r.settings,
        r.threshold,
        total,
    );
}
pub fn undo(f: &Frame, a: &mut Analysis, edit: Change) {
    for (i, v) in edit.before {
        a.labels[i] = v;
    }
    let labels = std::mem::take(&mut a.labels);
    refresh(f, a, labels);
}
pub fn apply(
    f: &Frame,
    a: &mut Analysis,
    tool: Tool,
    pts: &[Point],
    blocked: Option<&[u8]>,
) -> Result<Change, &'static str> {
    let (w, h) = (f.w, f.h);
    if pts.is_empty()
        || pts
            .iter()
            .any(|&[x, y]| !(x >= 0. && x <= w as f64 && y >= 0. && y <= h as f64))
    {
        return Err("取点越界");
    }
    let labels = &a.labels;
    let next = labels.iter().max().unwrap() + 1;
    let pick = |[x, y]: Point| {
        if x < w as f64 && y < h as f64 {
            let id = labels[y as usize * w + x as usize];
            if id != 0
                && a.report
                    .particles
                    .binary_search_by_key(&(id as usize - 1), |p| p.mask_index)
                    .is_ok()
            {
                return Ok(id);
            }
        }
        Err("请点选青色轮廓内的颗粒")
    };
    let id = if tool == Tool::Add {
        next
    } else {
        pick(pts[0])?
    };
    let mut out = labels.clone();
    match tool {
        Tool::Exclude => {
            for v in &mut out {
                if *v == id {
                    *v = 0;
                }
            }
        }
        Tool::Merge if pts.len() == 2 => {
            let other = pick(pts[1])?;
            if id == other
                || !labels.iter().enumerate().any(|(i, &v)| {
                    v == id
                        && near(i, w, h).any(|j| {
                            labels[j] == other
                                || (labels[j] == 0 && near(j, w, h).any(|k| labels[k] == other))
                        })
                })
            {
                return Err("只可合并相邻的两个颗粒");
            }
            for v in &mut out {
                if *v == other {
                    *v = id;
                }
            }
        }
        Tool::Split if pts.len() == 3 => {
            let (mut p, mut q) = (pts[1], pts[2]);
            if q < p {
                std::mem::swap(&mut p, &mut q);
            }
            let (dx, dy) = (q[0] - p[0], q[1] - p[1]);
            let len2 = dx * dx + dy * dy;
            if len2 < 1. {
                return Err("切线太短");
            }
            let pos = |i: usize| ((i % w) as f64 + 0.5 - p[0], (i / w) as f64 + 0.5 - p[1]);
            let mut m = vec![0; labels.len()];
            for (i, &v) in labels.iter().enumerate() {
                if v == id {
                    let (x, y) = pos(i);
                    if dx * y >= dy * x {
                        out[i] = next;
                        m[i] = 1;
                    } else {
                        m[i] = 2;
                    }
                }
            }
            if !connected(&m, 1, w) || !connected(&m, 2, w) {
                return Err("切线须将颗粒分成两个连通区域");
            }
            let mut seam = false;
            for (i, &v) in m.iter().enumerate() {
                if v != 0 && near(i, w, h).any(|j| m[j] == 3 - v) {
                    seam = true;
                    let (x, y) = pos(i);
                    if !(0.0..=len2).contains(&(x * dx + y * dy)) {
                        return Err("切线两端需延伸至颗粒外");
                    }
                }
            }
            if !seam {
                return Err("切线没有穿过颗粒");
            }
        }
        Tool::Transfer if pts.len() >= 5 => {
            let donor = pick(pts[1])?;
            if donor == id {
                return Err("请选两个不同的相邻晶粒");
            }
            let mut m = vec![0; labels.len()];
            fill(f, &pts[2..], &mut m, 1).map_err(|_| "请检查局部轮廓")?;
            let mut touches = false;
            for (i, v) in out.iter_mut().enumerate() {
                if m[i] == 1 && *v == donor {
                    if blocked.is_some_and(|b| b[i] != 0) {
                        return Err("修正进入屏蔽区");
                    }
                    touches |= near(i, w, h).any(|j| labels[j] == id);
                    *v = id;
                }
                m[i] = if *v == id {
                    1
                } else if *v == donor {
                    2
                } else {
                    0
                };
            }
            if !touches || !connected(&m, 1, w) || !connected(&m, 2, w) {
                return Err("选区须接触共享界，且两侧晶粒须保留并连通");
            }
        }
        Tool::Add | Tool::Redraw => {
            let polygon = &pts[usize::from(tool == Tool::Redraw)..];
            if polygon.len() < 3 {
                return Err("至少需要三个轮廓顶点");
            }
            let mut m = vec![0; labels.len()];
            fill(f, polygon, &mut m, 1).map_err(|_| "请检查轮廓是否自交或重叠")?;
            if !connected(&m, 1, w) {
                return Err("轮廓必须连通");
            }
            let mut overlap = false;
            for (i, &v) in m.iter().enumerate() {
                if v == 1 {
                    if blocked.is_some_and(|b| b[i] != 0) {
                        return Err("轮廓进入标注区");
                    }
                    if labels[i] != 0 && labels[i] != id {
                        return Err("轮廓与其他区域重叠");
                    }
                    overlap |= labels[i] == id;
                    out[i] = id;
                } else if out[i] == id {
                    out[i] = 0;
                }
            }
            if tool == Tool::Redraw && !overlap {
                return Err("新轮廓应覆盖部分原颗粒");
            }
        }
        _ => return Err("请完成取点"),
    }
    let before: Vec<_> = labels
        .iter()
        .enumerate()
        .filter_map(|(i, &v)| (v != out[i]).then_some((i, v)))
        .collect();
    if before.is_empty() {
        return Err("轮廓未变化");
    }
    refresh(f, a, out);
    Ok(Change {
        tool,
        points: pts.to_vec(),
        before,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::particles::Settings;
    fn test_image() -> (Frame, Analysis) {
        let f = Frame {
            w: 24,
            h: 20,
            bits: 8,
            gray: vec![80; 480],
            rgb: vec![80; 1440],
        };
        let mut labels = vec![0; 480];
        for y in 4..16 {
            labels[y * 24 + 4..y * 24 + 16].fill(1);
        }
        let a = measure(&f, vec![80; 480], labels, 1., Settings::default(), 100, 1);
        (f, a)
    }
    #[test]
    fn split_merge_undo() {
        let (f, mut a) = test_image();
        let original = a.labels.clone();
        let cut = apply(
            &f,
            &mut a,
            Tool::Split,
            &[[8., 8.], [10., 2.], [10., 18.]],
            None,
        )
        .unwrap();
        assert_eq!(a.report.particles.len(), 2);
        for p in &a.report.particles {
            assert_eq!(p.area_px, 72);
        }
        let divided = a.labels.clone();
        let patch = [
            [8., 8.],
            [14., 8.],
            [9., 6.],
            [12., 6.],
            [12., 9.],
            [9., 9.],
        ];
        assert!(apply(&f, &mut a, Tool::Transfer, &patch, Some(&[1; 480])).is_err());
        let delta = apply(&f, &mut a, Tool::Transfer, &patch, None).unwrap();
        assert_eq!(delta.before.len(), 6);
        assert!(divided
            .iter()
            .zip(&a.labels)
            .all(|(l, r)| (*l == 0) == (*r == 0)));
        assert_eq!(
            a.report.particles.iter().map(|p| p.area_px).sum::<usize>(),
            144
        );
        undo(&f, &mut a, delta);
        assert_eq!(a.labels, divided);
        let merge = apply(&f, &mut a, Tool::Merge, &[[14., 8.], [8., 8.]], None).unwrap();
        assert_eq!(a.report.particles[0].area_px, 144);
        undo(&f, &mut a, merge);
        assert_eq!(a.labels, divided);
        undo(&f, &mut a, cut);
        assert_eq!(a.labels, original);
        apply(
            &f,
            &mut a,
            Tool::Split,
            &[[8., 8.], [10., 18.], [10., 2.]],
            None,
        )
        .unwrap();
        assert_eq!(a.labels, divided);
    }
    #[test]
    fn edits_validate_and_recompute() {
        let (f, mut a) = test_image();
        let orig = a.labels.clone();
        let points = [[18., 4.], [22., 4.], [22., 9.], [18., 9.]];
        assert!(apply(&f, &mut a, Tool::Add, &points, Some(&[1; 480])).is_err());
        assert!(apply(
            &f,
            &mut a,
            Tool::Split,
            &[[6., 6.], [10., 9.], [10., 12.]],
            None
        )
        .is_err());
        assert_eq!(a.labels, orig);
        apply(&f, &mut a, Tool::Add, &points, None).unwrap();
        assert_eq!(a.report.particles[1].area_px, 20);
        assert!(apply(&f, &mut a, Tool::Add, &points, None).is_err());
        assert!(apply(&f, &mut a, Tool::Merge, &[[5., 5.], [19., 7.]], None).is_err());
        apply(
            &f,
            &mut a,
            Tool::Redraw,
            &[[5., 5.], [4., 4.], [12., 4.], [12., 12.], [4., 12.]],
            None,
        )
        .unwrap();
        assert_eq!(a.report.particles[0].area_px, 64);
        apply(&f, &mut a, Tool::Exclude, &[[5., 5.]], None).unwrap();
        assert_eq!(a.report.particles.len(), 1);
        assert_eq!(a.report.particles[0].mask_index, 1);
    }
}
