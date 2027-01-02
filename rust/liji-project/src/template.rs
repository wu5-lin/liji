use super::*;
fn zero(v: &usize) -> bool {
    *v == 0
}
const FORMAT: &str = "liji-particle-template/1";
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Plan {
    min_d: f64,
    max_d: f64,
    offset: i32,
    ws: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    geodesic: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    conservative: bool,
    #[serde(default, skip_serializing_if = "zero")]
    background: usize,
    border: bool,
    invert: bool,
    adaptive: bool,
    sensitivity: bool,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Template {
    format: String,
    version: String,
    parameters: Plan,
}

impl Plan {
    fn settings(&self) -> Result<Settings, String> {
        if self.geodesic && !self.ws {
            return Err("晶界增强需要拆分".into());
        }
        if !(0. <= self.min_d
            && self.min_d < self.max_d
            && self.max_d <= 1_000_000.
            && (-255..=255).contains(&self.offset)
            && [self.min_d, self.max_d]
                .iter()
                .all(|x| (x * 1000.).round() / 1000. == *x))
        {
            return Err("模板要求 0 ≤ 最小粒径 < 最大粒径 ≤ 1000000 µm，最多三位小数".into());
        }
        let settings = Settings {
            geodesic: self.geodesic,
            conservative: self.conservative,
            background: self.background,
            adaptive: self.adaptive,
            sensitivity: self.sensitivity,
            min_um: self.min_d,
            max_um: self.max_d,
            offset: self.offset,
            dark: self.invert,
            split: self.ws,
            drop_border: self.border,
        };
        if !settings.valid_mode() {
            return Err("Invalid refinement settings".into());
        }
        Ok(settings)
    }
}
pub fn read_template(path: &Path) -> Result<Settings, String> {
    extension(path, "lijit")?;
    let mut raw = Vec::new();
    File::open(path)
        .and_then(|f| f.take(16385).read_to_end(&mut raw))
        .map_err(|e| e.to_string())?;
    if raw.len() > 16384 {
        return Err("模板过大".into());
    }
    let doc: Template = serde_json::from_slice(&raw).map_err(|e| e.to_string())?;
    if doc.format != FORMAT {
        return Err("模板格式不支持".into());
    }
    doc.parameters.settings()
}
pub fn write_template(path: &Path, s: Settings) -> Result<(), String> {
    extension(path, "lijit")?;
    let parameters = Plan {
        min_d: s.min_um,
        max_d: s.max_um,
        offset: s.offset,
        ws: s.split,
        geodesic: s.geodesic,
        conservative: s.conservative,
        background: s.background,
        border: s.drop_border,
        invert: s.dark,
        adaptive: s.adaptive,
        sensitivity: s.sensitivity,
    };
    parameters.settings()?;
    let doc = Template {
        format: FORMAT.into(),
        version: env!("CARGO_PKG_VERSION").into(),
        parameters,
    };
    atomic(path, |w| {
        serde_json::to_writer_pretty(w, &doc).map_err(io::Error::other)
    })
}
