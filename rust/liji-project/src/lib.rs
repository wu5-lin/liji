//! Portable lossless projects. No stored path is opened during recovery.
mod template;
use liji_core::{panels::Bounds, Frame};
use liji_measure::{
    geometry::{Point, Query},
    roi::Region,
};
use liji_particle::{particles::Settings, revise::Tool};
use serde::{Deserialize, Serialize};
use std::{
    fs::{self, File},
    io::{self, BufReader, BufWriter, Read, Write},
    path::Path,
};
pub use template::{read_template, write_template};

const MAGIC: &[u8] = b"LIJI-NEXT\x01";
const MAX_DOC: usize = 32 << 20;
const MAX_PNG: usize = 256 << 20;
#[derive(Serialize, Deserialize)]
pub struct Edit {
    pub tool: Tool,
    pub points: Vec<Point>,
}
#[derive(Default, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct Material {
    pub pores: bool,
    pub grains: bool,
    pub independent: bool,
    pub relative: String,
    pub other: String,
    pub coverage: String,
}
#[derive(Default, Clone, Serialize, Deserialize)]
pub struct Checks {
    pub reference_um: std::collections::BTreeMap<usize, f64>,
    pub calibration: Option<[f64; 2]>,
}
impl Checks {
    pub fn relative(&self) -> Result<Option<f64>, String> {
        let Some([p, k]) = self.calibration else {
            return Ok(None);
        };
        let r = p / 100. / k;
        if p > 0. && k > 0. && r.is_finite() && r > 0. {
            Ok(Some(r))
        } else {
            Err("标定百分比和覆盖因子必须是有效正数".into())
        }
    }
    pub fn validate(&self, records: &[Query]) -> Result<(), String> {
        self.relative()?;
        if self.reference_um.iter().any(|(&i, &v)| {
            !v.is_finite() || v <= 0. || records.get(i).is_none_or(|q| q.kind != "length")
        }) {
            return Err("参考长度或记录编号无效".into());
        }
        Ok(())
    }
}
#[derive(Clone, Serialize, Deserialize)]
pub struct SavedRoi {
    pub region: Region,
    pub mask: bool,
    pub complete_only: bool,
    pub pores: bool,
}
#[derive(Serialize, Deserialize)]
pub struct Field {
    #[serde(default)]
    pub regions: Vec<SavedRoi>,
    #[serde(default)]
    pub tool: usize,
    #[serde(default)]
    pub materials_open: bool,
    #[serde(default)]
    pub checks: Checks,
    #[serde(default)]
    pub roi_history: Vec<Region>,
    #[serde(default)]
    pub material: Material,
    pub bounds: Bounds,
    pub index: usize,
    pub group: String,
    #[serde(default)]
    pub specimen: String,
    pub included: bool,
    pub scale: Option<f64>,
    pub bar_um: Option<f64>,
    pub legacy: bool,
    pub detected: bool,
    pub show_bar: bool,
    pub region: Region,
    pub auto: bool,
    pub level: String,
    pub mask: bool,
    pub roi_ready: bool,
    pub settings: Settings,
    pub grain_mask: bool,
    pub grain_view: bool,
    pub analyzed: bool,
    pub records: Vec<Query>,
    pub edits: Vec<Edit>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub annotations: Option<[Vec<u8>; 3]>,
    pub fingerprint: u32,
    pub count: usize,
    pub spacing: usize,
    pub zoom: f32,
    pub original: bool,
}
#[derive(Serialize, Deserialize)]
pub struct Source {
    pub name: String,
    pub fields: Vec<Field>,
}
#[derive(Serialize, Deserialize)]
pub struct Document {
    pub version: String,
    pub active: usize,
    pub compare: bool,
    pub sources: Vec<Source>,
}

pub fn fingerprint(
    labels: &[u32],
    masks: Option<(&[u8], &[u8])>,
    details: &impl Serialize,
) -> Result<u32, String> {
    let mut crc = crc32fast::Hasher::new();
    if let Some((valid, target)) = masks {
        crc.update(valid);
        crc.update(target);
    }
    for x in labels {
        crc.update(&x.to_le_bytes());
    }
    crc.update(&serde_json::to_vec(details).map_err(|e| e.to_string())?);
    Ok(crc.finalize())
}

impl Document {
    pub fn validate(&self) -> Result<(), String> {
        let mut fields = 0;
        let mut pixels = 0u64;
        for source in &self.sources {
            if source.name.is_empty()
                || source.name.contains(['/', '\\', ':'])
                || source.name.chars().any(char::is_control)
                || matches!(source.name.as_str(), "." | "..")
                || source.fields.is_empty()
            {
                return Err("图像名称或面板信息无效".into());
            }
            let [top, h, left, w] = source.fields[0].bounds;
            if top != 0
                || left != 0
                || h == 0
                || w == 0
                || h > 64_000_000
                || w > 64_000_000
                || h as u64 * w as u64 > 64_000_000
            {
                return Err("原图尺寸无效".into());
            }
            for (i, v) in source.fields.iter().enumerate() {
                let [a, b, c, d] = v.bounds;
                if v.index != i || a >= b || c >= d || b > h || d > w {
                    return Err("子图范围无效".into());
                }
                v.checks.validate(&v.records)?;
                pixels += (b - a) as u64 * (d - c) as u64;
                fields += 1;
                if fields > 4096 || pixels > 256_000_000 {
                    return Err("项目过大，请分批保存".into());
                }
                if i > 0
                    && source.fields[1..i].iter().any(|other| {
                        let [r, t, x, y] = other.bounds;
                        a < t && b > r && c < y && d > x
                    })
                {
                    return Err("子图重叠".into());
                }
                if [
                    &v.material.relative,
                    &v.material.other,
                    &v.material.coverage,
                ]
                .iter()
                .any(|s| s.len() > 64)
                    || v.scale.is_some_and(|s| s <= 0.)
                    || v.bar_um.is_some_and(|u| u <= 0.)
                    || v.settings.min_um < 0.
                    || v.settings.max_um <= v.settings.min_um
                    || !(-255..=255).contains(&v.settings.offset)
                    || v.group.chars().any(char::is_control)
                    || v.group.chars().count() > 64
                    || v.specimen.chars().count() > 64
                    || v.specimen.chars().any(char::is_control)
                    || !(1.0..=16.0).contains(&v.zoom)
                    || !matches!(v.count, 1 | 3 | 5 | 7 | 9)
                    || !(1..=999).contains(&v.spacing)
                    || (!v.analyzed && !v.edits.is_empty())
                    || (v.analyzed && v.scale.is_none())
                    || v.edits.len() > 4096
                    || v.regions.len() > 32
                    || v.regions.iter().any(|s| {
                        s.region.points.len() < 3 || s.region.exclusions.iter().any(|p| p.len() < 3)
                    })
                    || v.region.exclusions.iter().any(|p| p.len() < 3)
                    || v.records
                        .iter()
                        .flat_map(|q| &q.points)
                        .any(|&[x, y]| x < 0. || y < 0. || x > (d - c) as f64 || y > (b - a) as f64)
                {
                    return Err("项目标定、取点或分析参数无效".into());
                }
            }
        }
        if self.active >= fields {
            return Err("当前视野不存在".into());
        }
        Ok(())
    }
}

fn extension(path: &Path, ext: &str) -> Result<(), String> {
    if !path
        .extension()
        .is_some_and(|x| x.eq_ignore_ascii_case(ext))
    {
        return Err(format!("请选择 .{ext} 文件"));
    }
    Ok(())
}
pub fn atomic(
    path: &Path,
    write: impl FnOnce(&mut BufWriter<File>) -> io::Result<()>,
) -> Result<(), String> {
    let tmp = path.with_file_name(format!(
        ".liji-{}-{}.tmp",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos()
    ));
    let mut out = BufWriter::new(File::create_new(&tmp).map_err(|e| e.to_string())?);
    let result = write(&mut out)
        .and_then(|_| out.flush())
        .and_then(|_| out.get_ref().sync_all());
    drop(out);
    result.and_then(|_| fs::rename(&tmp, path)).map_err(|e| {
        let _ = fs::remove_file(tmp);
        e.to_string()
    })
}
fn block(w: &mut impl Write, bytes: &[u8], limit: usize) -> io::Result<()> {
    if bytes.len() > limit {
        return Err(io::Error::other("数据超出项目限制"));
    }
    w.write_all(&(bytes.len() as u32).to_le_bytes())?;
    w.write_all(&crc32fast::hash(bytes).to_le_bytes())?;
    w.write_all(bytes)
}
fn unpack(r: &mut impl Read, limit: usize) -> io::Result<Vec<u8>> {
    let mut len = [0; 4];
    let mut crc = [0; 4];
    r.read_exact(&mut len)?;
    r.read_exact(&mut crc)?;
    let size = u32::from_le_bytes(len) as usize;
    if size > limit {
        return Err(io::Error::other("项目块长度异常"));
    }
    let mut bytes = vec![0; size];
    r.read_exact(&mut bytes)?;
    if crc32fast::hash(&bytes) != u32::from_le_bytes(crc) {
        return Err(io::Error::other("项目校验失败，文件可能损坏"));
    }
    Ok(bytes)
}
pub fn backup(source: &Path, dest: &Path) -> Result<(), String> {
    let mut f = File::open(source).map_err(|e| e.to_string())?;
    let mut magic = [0; MAGIC.len()];
    if f.read_exact(&mut magic).is_err() || magic != MAGIC {
        return Err("目标不是有效项目，请另存".into());
    }
    atomic(dest, |w| {
        w.write_all(MAGIC)?;
        io::copy(&mut f, w)?;
        Ok(())
    })
}
pub fn save(path: &Path, doc: &Document, frames: &[&Frame]) -> Result<(), String> {
    extension(path, "lijn")?;
    doc.validate()?;
    if frames.len() != doc.sources.len() {
        return Err("项目原图数量不匹配".into());
    }
    atomic(path, |w| {
        w.write_all(MAGIC)?;
        block(w, &serde_json::to_vec(doc)?, MAX_DOC)?;
        for (src, frame) in doc.sources.iter().zip(frames) {
            if frame.bounds() != src.fields[0].bounds {
                return Err(io::Error::other("原图与视野不一致"));
            }
            let mut png = vec![];
            frame.write_png(&mut png).map_err(io::Error::other)?;
            block(w, &png, MAX_PNG)?;
        }
        Ok(())
    })
}
pub fn load(path: &Path) -> Result<(Document, Vec<Frame>), String> {
    extension(path, "lijn")?;
    let mut r = BufReader::new(File::open(path).map_err(|e| e.to_string())?);
    let mut magic = [0; MAGIC.len()];
    if r.read_exact(&mut magic).is_err() || magic != MAGIC {
        return Err("项目格式或版本不支持".into());
    }
    let doc: Document =
        serde_json::from_slice(&unpack(&mut r, MAX_DOC).map_err(|e| e.to_string())?)
            .map_err(|e| e.to_string())?;
    doc.validate()?;
    let mut frames = vec![];
    for src in &doc.sources {
        let f = Frame::from_png(&unpack(&mut r, MAX_PNG).map_err(|e| e.to_string())?)?;
        if f.bounds() != src.fields[0].bounds {
            return Err("项目原图校验失败".into());
        }
        frames.push(f);
    }
    if r.read(&mut [0]).map_err(|e| e.to_string())? != 0 {
        return Err("项目包含额外数据".into());
    }
    Ok((doc, frames))
}
