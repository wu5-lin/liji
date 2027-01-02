//! Read the saved Python revision. Never follow paths outside the project directory.
use super::*;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, io::Read, path::Path};
#[derive(Deserialize)]
struct Doc {
    format: String,
    source: String,
    folder: bool,
    images: Vec<Image>,
    saved: State,
    draft: Option<serde_json::Value>,
    previous: Option<serde_json::Value>,
}
#[derive(Deserialize)]
struct Image {
    file: String,
    panel: Option<usize>,
    shape: Vec<usize>,
    dtype: String,
    bounds: Vec<usize>,
    bar: Option<[f64; 5]>,
    sha256: String,
}
#[derive(Deserialize)]
struct State {
    index: usize,
    mode: String,
    scale: String,
    images: BTreeMap<String, Record>,
    min_d: f64,
    max_d: f64,
    offset: i32,
    ws: bool,
    invert: bool,
    border: bool,
    adaptive: bool,
    sensitivity: bool,
    auto: bool,
    dark: bool,
    panel_mask: bool,
    level: Option<u16>,
    other_level: Option<u16>,
    lines: usize,
    spacing: usize,
    #[serde(default)]
    groups: Vec<String>,
}
#[derive(Deserialize)]
struct Record {
    measures: Vec<Measure>,
    roi: Vec<(Vec<Point>, Vec<Vec<Point>>)>,
    edits: Vec<Edit>,
    digest: String,
    calibration: Option<[f64; 2]>,
}
#[derive(Deserialize)]
struct Measure {
    #[serde(flatten)]
    query: Query,
    expected_um: Option<f64>,
}
#[derive(Deserialize)]
struct Edit {
    kind: String,
    target: u32,
    other: u32,
    points: Vec<Point>,
}
fn local(root: &Path, name: &str) -> Result<PathBuf, String> {
    if name.is_empty()
        || name.trim() != name
        || name == "."
        || name == ".."
        || name.contains(['/', '\\', ':', '\0'])
    {
        return Err("项目路径无效".into());
    }
    let path = root.join(name);
    let resolved = path
        .canonicalize()
        .map_err(|_| format!("请将原图或原文件夹 {name} 放在 .liji 旁"))?;
    if resolved.parent() != Some(root) {
        return Err("原图路径越界".into());
    }
    Ok(resolved)
}
fn scale(raw: &str) -> Result<String, String> {
    let s = raw.trim().to_lowercase().replace(['μ', 'µ'], "u");
    if s.is_empty() {
        return Ok(String::new());
    }
    let (n, k) = [("um", 1.), ("nm", 0.001), ("mm", 1000.)]
        .into_iter()
        .find_map(|(suffix, k)| s.strip_suffix(suffix).map(|n| (n, k)))
        .unwrap_or((&s, 1.));
    let x = n
        .trim()
        .parse::<f64>()
        .map_err(|_| "无法识别 Python 标定单位")?
        * k;
    if !x.is_finite() || x <= 0. {
        return Err("无效标定".into());
    }
    Ok(x.to_string())
}
fn check(f: &Frame, m: &Image) -> Result<(), String> {
    let hash = if f.bits == 16 && m.dtype == "uint16" && m.shape == [f.h, f.w] {
        let mut h = Sha256::new();
        for n in &f.gray {
            h.update(n.to_le_bytes())
        }
        h.finalize()
    } else if f.bits == 8 && m.dtype == "uint8" && m.shape == [f.h, f.w, 3] {
        Sha256::digest(&f.rgb)
    } else {
        return Err("原图位深或尺寸不符".into());
    };
    if format!("{hash:x}") != m.sha256 {
        return Err("原图像素校验失败，请使用保存项目时的原始文件".into());
    }
    Ok(())
}
fn replay(v: &mut Lab, r: &Record) -> Result<(), String> {
    if r.edits.is_empty() {
        return Ok(());
    }
    if r.edits.len() > 4096 {
        return Err("修正数量过多".into());
    }
    v.measure_grains()?;
    let f = v.frame.as_ref().unwrap();
    let a = v.grains.as_mut().unwrap();
    let mut h = Sha256::new();
    for x in &a.labels {
        h.update(x.to_le_bytes())
    }
    if format!("{:x}", h.finalize()) != r.digest {
        return Err("原分割标签校验失败，无法安全迁移修正".into());
    }
    let mask = v.bar.filter(|_| v.grain_mask).map(|b| b.mask(f, v.legacy));
    for edit in &r.edits {
        let pts = &edit.points;
        let tool = match (edit.kind.as_str(), pts.len()) {
            ("exclude", 1) => Tool::Exclude,
            ("merge", 2) => Tool::Merge,
            ("split", 3) => Tool::Split,
            ("add", 3..=4096) => Tool::Add,
            ("redraw", 4..=4096) => Tool::Redraw,
            _ => return Err("无法识别修正".into()),
        };
        let hit = |[x, y]: Point| {
            if x >= 0. && x < f.w as f64 && y >= 0. && y < f.h as f64 {
                a.labels[y as usize * f.w + x as usize]
            } else {
                0
            }
        };
        if (tool != Tool::Add && hit(pts[0]) != edit.target)
            || (tool == Tool::Merge && hit(pts[1]) != edit.other)
        {
            return Err("修正目标不一致".into());
        }
        v.changes
            .push(revise::apply(f, a, tool, pts, mask.as_deref())?);
    }
    Ok(())
}
pub(super) fn import(path: &Path) -> Result<Workspace, String> {
    import_revision(path, 0)
}
pub(super) fn import_revision(path: &Path, revision: usize) -> Result<Workspace, String> {
    let mut bytes = vec![];
    std::fs::File::open(path)
        .and_then(|f| f.take(33554433).read_to_end(&mut bytes))
        .map_err(|e| e.to_string())?;
    if bytes.len() > 33554432 {
        return Err("项目超过 32 MiB".into());
    }
    let doc: Doc =
        serde_json::from_slice(&bytes).map_err(|e| format!("Python 项目结构无效 · {e}"))?;
    let s = match revision {
        0 => doc.saved,
        1 | 2 => serde_json::from_value(
            if revision == 1 {
                doc.draft
            } else {
                doc.previous
            }
            .ok_or("项目没有此版本")?,
        )
        .map_err(|e| e.to_string())?,
        _ => return Err("未知版本".into()),
    };
    let n = doc.images.len();
    if doc.format != "liji/1"
        || n > 4096
        || s.index >= n
        || !(s.groups.is_empty() || s.groups.len() == n)
        || s.lines > 4
        || !(1..=999).contains(&s.spacing)
        || !matches!(s.mode.as_str(), "roi" | "geometry" | "grains")
        || s.images.keys().any(|k| {
            !k.parse::<usize>()
                .is_ok_and(|i| i < n && i.to_string() == *k)
        })
    {
        return Err("项目索引或版本无效".into());
    }
    let parent = path.canonicalize().map_err(|e| e.to_string())?;
    let root = local(parent.parent().ok_or("缺少目录")?, &doc.source)?;
    if root.is_dir() != doc.folder || (!doc.folder && n > 1 && doc.images[0].panel != Some(1)) {
        return Err("原图类型不符".into());
    }
    let mut w = Workspace::default();
    let mut total = 0usize;
    let mut seen = std::collections::HashSet::new();
    for (i, m) in doc.images.iter().enumerate() {
        let file = if doc.folder {
            local(&root, &m.file)?
        } else if m.file == doc.source {
            root.clone()
        } else {
            return Err("项目文件名不符".into());
        };
        if !file.is_file() {
            return Err("原图文件无效".into());
        }
        let panel = m.panel.unwrap_or(0);
        if panel == 0 || i == 0 {
            if !seen.insert(file.clone()) {
                return Err("重复原图".into());
            }
            let f = Frame::load(&file)?;
            total += f.gray.len();
            let b = f.bounds();
            w.views.push(Lab::view(file.clone(), f, b, 0, panel == 0));
        }
        if panel > 0 {
            if doc.folder || panel != i + 1 || m.bar.is_none() {
                return Err("子图序号或标定无效".into());
            }
            let b: Bounds = m.bounds.as_slice().try_into().map_err(|_| "子图范围错误")?;
            let [y, t, x, r] = b;
            let f = w.views[0].frame.as_ref().unwrap();
            if y >= t
                || t > f.h
                || x >= r
                || r > f.w
                || w.views[1..].iter().any(|v| {
                    let [a, b, c, d] = v.bounds;
                    y < b && t > a && x < d && r > c
                })
            {
                return Err("无效或重叠子图".into());
            }
            let crop = f.crop(b);
            total += crop.gray.len();
            w.views.push(Lab::view(file, crop, b, panel, true));
        } else if !m.bounds.is_empty() || m.bar.is_some() {
            return Err("不支持此裁切记录".into());
        }
        if total > 256_000_000 {
            return Err("图像过多，请分批导入".into());
        }
        if i == s.index {
            w.active = w.views.len() - 1
        }
        let v = w.views.last_mut().unwrap();
        check(v.frame.as_ref().unwrap(), m)?;
        v.legacy = true;
        if let Some([um, width, row, left, right]) = m.bar {
            let b = v.bar.ok_or("无法复现标尺")?;
            if [
                (width, b.legacy.width_px),
                (row, b.row as f64),
                (left, b.legacy.left),
                (right, b.legacy.right),
            ]
            .iter()
            .any(|(a, b)| (a - b).abs() > 1e-8)
            {
                return Err("Python 标尺端点不匹配".into());
            }
            v.apply_bar(um)?;
            v.length = um.to_string();
        } else {
            v.scale = scale(&s.scale)?
        }
        if let Some(name) = s.groups.get(i) {
            v.group = name.trim().into();
            v.included = !v.group.is_empty();
        }
        v.settings = Settings {
            geodesic: false,
            background: 0,
            conservative: false,
            adaptive: s.adaptive,
            sensitivity: s.sensitivity,
            min_um: s.min_d,
            max_um: s.max_d,
            offset: s.offset,
            split: s.ws,
            dark: s.invert,
            drop_border: s.border,
        };
        v.auto = s.auto;
        v.mask = s.panel_mask && panel > 0;
        v.grain_view = s.mode == "grains";
        v.region.dark = s.dark;
        v.count = 1 + 2 * s.lines;
        v.spacing = s.spacing;
        if !s.auto {
            let level = if m.dtype == doc.images[s.index].dtype {
                s.level
            } else {
                s.other_level
            }
            .ok_or("缺少对应位深的阈值")?;
            if m.dtype == "uint8" && level > 255 {
                return Err("阈值超过 8 位范围".into());
            }
            v.level = level.to_string();
        }
        v.note = "已导入 Python 记录及 ROI · 请另存为 .lijn".into();
        if let Some(r) = s.images.get(&i.to_string()) {
            let factor = v.calibration()?;
            v.checks.calibration = r.calibration;
            for entry in &r.measures {
                if let Some(um) = entry.expected_um {
                    v.checks.reference_um.insert(v.records.len(), um);
                }
                let q = &entry.query;
                if q.points.len() > 4096
                    || q.kind == "width"
                        && (!(1..=9).contains(&q.count) || !(1. ..=999.).contains(&q.spacing))
                {
                    return Err("几何参数无效".into());
                }
                let value = q.read(v.frame.as_ref().unwrap(), factor)?;
                v.records.push((q.clone(), value, factor));
            }
            if let Some((outline, excluded)) = r.roi.last() {
                for (p, e) in &r.roi[..r.roi.len() - 1] {
                    v.roi_history.push(Region {
                        points: p.clone(),
                        exclusions: e.clone(),
                        ..Default::default()
                    });
                }
                v.region.points = outline.clone();
                v.region.exclusions = excluded.clone();
                match v.analyze() {
                    Ok(()) => (),
                    Err("uniform") => {
                        v.note = "已保留 ROI · 灰度单一，无法自动分割，请核对阈值".into()
                    }
                    Err(e) => return Err(e.into()),
                }
            }
            replay(v, r)?;
        }
    }
    w.status = format!(
        "已核对原图 · 导入 Python {}，请另存",
        ["已保存版本", "草稿", "上一版"][revision]
    );
    w.validate_import()?;
    Ok(w)
}
#[test]
fn migration_units() {
    assert_eq!(scale("25 nm").unwrap(), "0.025");
    assert_eq!(scale("1.5 μm").unwrap(), "1.5");
    assert!(scale("NaN").is_err());
}
