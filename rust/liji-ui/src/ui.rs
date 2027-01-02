mod locale;
mod preferences;
mod workbench;
use locale::{accent, dark, english, ink, lang, surface, t, tint, warn};
macro_rules! bi_format {
 ($zh:literal,$en:literal $(,$arg:expr)* $(,)?)=>{if english(){format!($en $(,$arg)*)}else{format!($zh $(,$arg)*)}};
}
use crate::{
    charts,
    geometry::{Point, Query, Reading},
    panels::{Bar, Bounds},
    particles::{self, Analysis, Settings},
    revise::{self, Change, Tool},
    roi::{self, Frame, Region, ResultMap},
};
use eframe::egui::{self, Color32, Pos2, RichText, Stroke, TextureHandle, Vec2};
use std::path::PathBuf;
const TEAL: Color32 = Color32::from_rgb(0, 117, 107);
const INK: Color32 = Color32::from_rgb(23, 48, 66);
const GOLD: Color32 = Color32::from_rgb(255, 199, 73);
const TOOLS: [(&str, &str, usize); 13] = [
    ("矩形", "rect", 2),
    ("多边形", "polygon", 0),
    ("排除框", "exclude", 2),
    ("长度", "length", 2),
    ("夹角", "angle", 3),
    ("面积", "area", 0),
    ("测宽", "width", 2),
    ("自动厚度", "film", 2),
    ("手动厚度", "film_manual", 2),
    ("晶界截线", "intercept", 2),
    ("连续扫描", "scan", 3),
    ("多层测厚", "layers", 0),
    ("自动多层", "stack", 3),
];
#[derive(Default)]
struct Lab {
    regions: Vec<liji_project::SavedRoi>,
    local_rows: Vec<quantitative::Local>,
    complete_only: bool,
    selected_particle: Option<usize>,
    locate: bool,
    reveal: bool,
    table_open: bool,
    checks: liji_project::Checks,
    check_input: quality::Inputs,
    roi_history: Vec<Region>,
    studio: studio::Studio,
    review: Option<review::Review>,
    review_kind: usize,
    tolerance: usize,
    show_errors: bool,
    material: liji_project::Material,
    materials_open: bool,
    expand_scale: bool,
    crossings: String,
    file: Option<PathBuf>,
    bounds: Bounds,
    draft: Bounds,
    index: usize,
    bar: Option<Bar>,
    length: String,
    applied: Option<f64>,
    legacy: bool,
    mask: bool,
    show_bar: bool,
    frame: Option<std::sync::Arc<Frame>>,
    job: Option<worker::Interactive>,
    texture: Option<TextureHandle>,
    region: Region,
    result: Option<ResultMap>,
    grain_view: bool,
    contact_overlay: bool,
    included: bool,
    group: String,
    specimen: String,
    changes: Vec<Change>,
    mode: Tool,
    picks: Vec<Point>,
    grains: Option<Analysis>,
    settings: Settings,
    grain_mask: bool,
    original: bool,
    scale: String,
    level: String,
    auto: bool,
    pending: Vec<Point>,
    records: Vec<(Query, Reading, Option<f64>)>,
    tool: usize,
    count: usize,
    spacing: usize,
    zoom: f32,
    note: String,
    smoke: Option<PathBuf>,
    ticks: u8,
}
impl Lab {
    fn view(file: PathBuf, frame: Frame, bounds: Bounds, index: usize, detect: bool) -> Self {
        let bar = if detect { frame.bar() } else { None };
        let note = if !detect {
            "已拆分，切换子图核对标尺"
        } else if bar.is_some() {
            "请核对金色标尺位置并输入实际长度"
        } else {
            "未识别可靠标尺，可手动输入比例尺"
        };
        Self {
            group: if index == 0 {
                "样品 1".into()
            } else {
                format!("P{index}")
            },
            included: detect,
            file: Some(file),
            frame: Some(frame.into()),
            bounds,
            draft: bounds,
            index,
            bar,
            show_bar: true,
            grain_mask: bar.is_some() && index > 0,
            note: note.into(),
            ..Self::empty()
        }
    }
    fn apply_bar(&mut self, um: f64) -> Result<(), &'static str> {
        let scale = self
            .bar
            .and_then(|b| b.scale(um, self.legacy))
            .ok_or("请核对标尺及实际长度")?;
        self.material.independent = false;
        self.scale = scale.to_string();
        self.invalidate();
        self.applied = Some(um);
        self.note = "已按当前子图标定，请重新分析 ROI".into();
        Ok(())
    }
    fn clear_auto(&mut self) {
        if self.applied.take().is_some() {
            self.scale.clear();
        }
        self.invalidate();
    }
    fn annotation(&self) -> Option<Vec<u8>> {
        if self.mask {
            Some(self.bar?.mask(self.frame.as_ref()?, self.legacy))
        } else {
            None
        }
    }
    fn empty() -> Self {
        Self {
            auto: true,
            zoom: 1.,
            count: 5,
            spacing: 4,
            note: "可拖入 PNG、TIFF、BMP 或 JPEG".into(),
            ..Default::default()
        }
    }
    fn invalidate(&mut self) {
        self.local_rows.clear();
        if self.changes.is_empty()
            && self
                .grains
                .as_ref()
                .is_some_and(|a| self.calibration().ok().flatten() != Some(a.report.scale))
        {
            self.picks.clear();
            self.grains = None;
            self.clear_review();
            self.material.grains = false;
            self.selected_particle = None;
            self.local_rows.clear();
        }
        self.result = None;
        self.material.pores = false;
        self.texture = None;
        self.original = false;
        self.note = "设置已变更，请重新分析".into();
    }
    fn calibration(&self) -> Result<Option<f64>, &'static str> {
        if self.scale.trim().is_empty() {
            return Ok(None);
        }
        let n = self
            .scale
            .trim()
            .parse::<f64>()
            .map_err(|_| "请输入有效比例尺")?;
        if n > 0. && n.is_finite() {
            Ok(Some(n))
        } else {
            Err("请输入正数比例尺")
        }
    }
    fn analyze(&mut self) -> Result<(), &'static str> {
        if !self.pending.is_empty() {
            return Err("请先完成取点或按 Esc 取消");
        }
        self.region.scale = self.calibration()?;
        self.region.threshold = if self.auto {
            None
        } else {
            Some(self.level.trim().parse().map_err(|_| "请输入整数阈值")?)
        };
        let frame = self.frame.as_ref().ok_or("请先打开图像")?;
        self.result = Some(roi::analyze(
            frame,
            &self.region,
            self.annotation().as_deref(),
        )?);
        self.original = false;
        self.texture = None;
        self.note = "分析完成  ·  青色为目标，暗区已排除".into();
        Ok(())
    }
    fn finish(&mut self) -> Result<(), &'static str> {
        let (_, kind, n) = TOOLS[self.tool];
        if self.pending.len() < 3 && n == 0 {
            return Err("至少需要三个点");
        }
        if n != 0 && self.pending.len() != n {
            return Err("点数不符");
        }
        let mut pts = self.pending.clone();
        if kind == "rect" || kind == "exclude" {
            let [x, y] = pts[0];
            let [u, v] = pts[1];
            pts = vec![[x, y], [u, y], [u, v], [x, v]];
        }
        if self.tool < 3 {
            crate::geometry::measure("area", &pts, None)?;
            self.roi_history.push(self.region.clone());
            if kind == "exclude" {
                self.region.exclusions.push(pts)
            } else {
                self.region.points = pts;
                self.region.exclusions.clear()
            }
            self.invalidate();
        } else {
            let q = Query {
                kind: kind.into(),
                points: pts,
                count: if kind == "intercept" {
                    self.crossings
                        .trim()
                        .parse::<usize>()
                        .ok()
                        .filter(|n| *n <= 1_000_000)
                        .ok_or("请输入晶界交点数")?
                } else {
                    self.count
                },
                spacing: self.spacing as f64,
            };
            let reading = q.read(
                self.frame.as_ref().ok_or("请打开图像")?,
                self.calibration()?,
            )?;
            if kind == "intercept" {
                self.crossings.clear();
            }
            if matches!(kind, "film" | "film_manual") {
                self.material.independent = false;
            }
            self.records.push((q, reading, self.calibration()?));
            self.note = "测量已记录".into();
        }
        self.pending.clear();
        Ok(())
    }
    fn export(&self) -> Result<(), String> {
        let frame = self.frame.as_ref().ok_or("请先打开图像")?;
        if !self.pending.is_empty() || !self.picks.is_empty() {
            return Err("请先完成取点".into());
        }
        if self.result.is_none() && self.records.is_empty() && self.grains.is_none() {
            return Err("没有可导出的结果".into());
        }
        let scale = self.calibration()?;
        let mut measurements = vec![];
        for (q, _, _) in &self.records {
            measurements.push(serde_json::json!({"query":q,"reading":q.read(frame,scale)?}));
        }
        let doc = serde_json::json!({"lab":env!("CARGO_PKG_VERSION"),
        "panel_index":self.index,"bounds_r0_r1_c0_c1":self.bounds,
        "bar_candidate":self.bar,"bar_um":self.applied,"mask_annotations":self.mask,
        "edge_mode":if self.legacy{"legacy_0.8.0"}else{"linear_half_height"},
        "calibration":if self.applied.is_some(){"detected"}else if scale.is_some(){"manual"}else{"pixels"},"image":self.file.as_ref().and_then(|x|x.file_name()).map(|x|x.to_string_lossy()),
 "width":frame.w,"height":frame.h,"bits":frame.bits,"um_per_px":scale,
 "region":self.result.as_ref().map(|_|&self.region),"roi":self.result.as_ref().map(|r|&r.stats),
 "particle_mask_annotations":self.grain_mask,"particle_scope":"panel",
        "group":self.group,"corrections":self.changes,
        "particle_analysis":self.grains.as_ref().map(|g|&g.report),
        "geometry":measurements});
        if let Some(path) = rfd::FileDialog::new()
            .set_file_name(format!("measurement-p{}.json", self.index))
            .add_filter("JSON", &["json"])
            .save_file()
        {
            if !path
                .extension()
                .is_some_and(|x| x.eq_ignore_ascii_case("json"))
            {
                return Err("请选择 JSON 文件".into());
            }
            let data = serde_json::to_vec_pretty(&doc).map_err(|e| e.to_string())?;
            use std::io::Write;
            std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(path)
                .and_then(|mut f| f.write_all(&data))
                .map_err(|e| bi_format!("请指定新文件  ·  {e}", "Choose a new file · {e}"))?;
        }
        Ok(())
    }
    fn measure_grains(&mut self) -> Result<(), &'static str> {
        let f = self.frame.as_ref().ok_or("请打开图像")?;
        let scale = self.calibration()?.ok_or("请先核对并确认标定")?;
        let blocked = if self.grain_mask {
            Some(self.bar.ok_or("未识别标尺")?.mask(f, self.legacy))
        } else {
            None
        };
        if !self.changes.is_empty() {
            return Err("请先撤销手动修正，或直接使用修正结果");
        }
        let result = particles::analyze(f, blocked.as_deref(), scale, self.settings)?;
        self.install_analysis(result);
        Ok(())
    }
    fn install_analysis(&mut self, result: Analysis) {
        self.picks.clear();
        self.clear_review();
        self.grains = Some(result);
        self.original = false;
        self.material.grains = false;
        self.selected_particle = None;
        self.local_rows.clear();
        self.note = if self.settings.geodesic {
            "候选晶界需复核 · 橙色接触界，青色外缘"
        } else {
            "青色轮廓为入选颗粒，悬停查看粒径"
        }
        .into();
    }
    fn correct(&mut self) {
        let mask = if self.grain_mask {
            self.bar
                .map(|b| b.mask(self.frame.as_ref().unwrap(), self.legacy))
        } else {
            None
        };
        if let (Some(f), Some(a)) = (&self.frame, &mut self.grains) {
            self.note = match revise::apply(f, a, self.mode, &self.picks, mask.as_deref()) {
                Ok(c) => {
                    self.changes.push(c);
                    self.review = None;
                    self.show_errors = false;
                    self.material.grains = false;
                    self.selected_particle = None;
                    self.local_rows.clear();
                    self.texture = None;
                    self.original = false;
                    bi_format!(
                        "已更新 · 当前保留 {} 个颗粒",
                        "Updated · {} retained",
                        a.report.particles.len()
                    )
                }
                Err(e) => e.into(),
            };
        }
        self.picks.clear();
    }
    fn undo_grain(&mut self) {
        if self.picks.pop().is_some() {
            return;
        }
        if let (Some(f), Some(a), Some(c)) = (&self.frame, &mut self.grains, self.changes.pop()) {
            revise::undo(f, a, c);
            self.review = None;
            self.show_errors = false;
            self.material.grains = false;
            self.selected_particle = None;
            self.local_rows.clear();
            self.texture = None;
            self.note = "已撤销上一步修正".into();
        }
    }
    fn edit_controls(&mut self, ui: &mut egui::Ui) {
        ui.separator();
        ui.heading(t("轮廓修正"));
        let old = self.mode;
        ui.horizontal_wrapped(|ui| {
            for (m, name) in [
                (Tool::Inspect, t("查看")),
                (Tool::Exclude, t("剔除")),
                (Tool::Merge, t("合并")),
                (Tool::Split, t("切分")),
                (Tool::Add, t("补画")),
                (Tool::Redraw, t("重画")),
                (Tool::Transfer, t("移界")),
            ] {
                ui.selectable_value(&mut self.mode, m, name);
            }
        });
        if old != self.mode {
            self.picks.clear();
            self.original = false;
            self.texture = None;
        }
        ui.small(match self.mode {
            Tool::Inspect => t("悬停查看编号与粒径"),
            Tool::Exclude => t("单击颗粒剔除，可撤销"),
            Tool::Merge => t("依次点选两枚相邻颗粒"),
            Tool::Split => t("先选颗粒，再点切线两端，均须越过边缘"),
            Tool::Add => t("沿漏检轮廓取点，按 Enter 闭合"),
            Tool::Transfer => t("点接收晶粒、相邻晶粒，再圈出要转移的局部并闭合"),
            Tool::Redraw => t("先选颗粒，再沿新轮廓取点并闭合"),
        });
        ui.horizontal_wrapped(|ui| {
            if matches!(self.mode, Tool::Add | Tool::Redraw | Tool::Transfer)
                && ui.button(t("闭合")).clicked()
            {
                self.correct();
            }
            if ui.button(t("取消取点")).clicked() {
                self.picks.clear();
            }
            if ui
                .button(bi_format!("撤销 ({})", "Undo ({})", self.changes.len()))
                .clicked()
            {
                self.undo_grain();
            }
        });
        if !self.changes.is_empty() {
            ui.colored_label(accent(), t("已修正 · 参数已锁定，撤销后可更改"));
        }
    }
    fn grain_controls(&mut self, ui: &mut egui::Ui) {
        if let Some(a) = &self.grains {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(bi_format!(
                        "{} 个入选",
                        "{} selected",
                        a.report.particles.len()
                    ))
                    .strong()
                    .size(18.)
                    .color(accent()),
                );
                if let Some([_, m, _]) = a.report.d10_d50_d90_um {
                    ui.label(format!("D50  {m:.4} µm"));
                }
            });
        } else {
            ui.heading(RichText::new(t("颗粒与晶界")).color(accent()));
        }
        ui.small(t("按当前整张子图统计，不使用 ROI 选区"));
        ui.add_enabled_ui(self.changes.is_empty(), |ui| {
            let before = (self.settings, self.grain_mask);
            if self.bar.is_some() {
                ui.checkbox(&mut self.grain_mask, t("屏蔽顶部 16% 和标尺区"));
            }
            let s = &mut self.settings;
            ui.horizontal(|ui| {
                ui.label(t("粒径"));
                ui.add(
                    egui::DragValue::new(&mut s.min_um)
                        .speed(0.05)
                        .range(0.0..=1e9),
                );
                ui.label(t("至"));
                ui.add(
                    egui::DragValue::new(&mut s.max_um)
                        .speed(0.1)
                        .range(0.0..=1e9),
                );
                ui.label("µm");
            });
            ui.horizontal(|ui| {
                ui.checkbox(&mut s.adaptive, t("自适应 · 8 位"));
                if s.adaptive {
                    ui.checkbox(&mut s.dark, t("反相（亮颗粒）"));
                    return;
                }
                ui.label(t("阈值偏移"))
                    .on_hover_text(t("按原始位深的灰度单位调整"));
                ui.add(egui::DragValue::new(&mut s.offset).range(-255..=255));
                ui.checkbox(&mut s.dark, t("暗色颗粒"));
            });
            ui.horizontal(|ui| {
                ui.checkbox(&mut s.split, t("拆分粘连"));
                ui.checkbox(&mut s.drop_border, t("排除触边"));
            });
            ui.checkbox(&mut s.sensitivity, t("批量导出时复算全局阈值 ±1"));
            if s.split {
                ui.checkbox(&mut s.geodesic, t("晶界增强 · 保留粘连区面积"));
            } else {
                s.geodesic = false;
            }
            if s.geodesic {
                ui.horizontal(|ui| {
                    ui.colored_label(warn(), t("橙色 · 候选接触界"));
                    ui.colored_label(accent(), t("青色 · 外缘"));
                });
            }
let tip=lang("比较全局偏移和局部高斯，保留粒径及拆分设置","Compare global offsets and local Gaussian masks. Keep size and splitting settings.");
if ui.button(lang("自动推荐并识别","Recommend & detect")).on_hover_text(tip).clicked(){
 if let Err(e)=self.start_recommended(){self.note=e;}
}
            if before != (self.settings, self.grain_mask) {
                self.changes.clear();
                self.picks.clear();
                self.grains = None;
                self.clear_review();
                self.material.grains = false;
                self.selected_particle = None;
                self.local_rows.clear();
                self.texture = None;
                self.note = t("参数已更改，请重新识别").into();
            }
            if ui
                .add_sized(
                    [ui.available_width(), 34.],
                    egui::Button::new(RichText::new(t("识别颗粒")).color(Color32::WHITE))
                        .fill(TEAL),
                )
                .clicked()
            {
                if let Err(e) = self.start_analysis() {
                    self.note = e;
                }
            }
        });
        if self.grains.is_some() {
            self.spatial_controls(ui);
            ui.toggle_value(
                &mut self.table_open,
                lang(
                    "形貌明细表 · 点击颗粒定位",
                    "Morphology table · click to locate",
                ),
            );
            self.review_controls(ui);
            self.edit_controls(ui);
        }
        let Some(a) = &self.grains else { return };
        let r = &a.report;
        ui.label(
            RichText::new(bi_format!("{} 个颗粒", "{} particles", r.particles.len()))
                .size(22.)
                .color(accent()),
        );
        ui.small(bi_format!(
            "分割区域 {}   ·   阈值 {}",
            "Regions {}   ·   Threshold {}",
            r.total,
            if r.settings.adaptive {
                t("局部高斯 51 / C=15").into()
            } else {
                r.threshold.to_string()
            }
        ));
        if ui.checkbox(&mut self.original, t("查看原图")).changed() {
            self.texture = None;
        }
        if let (Some(mean), Some([lo, mid, hi])) = (r.mean_um, r.d10_d50_d90_um) {
            ui.label(bi_format!(
                "平均等效直径  {mean:.4} µm",
                "Mean diameter  {mean:.4} µm"
            ));
            ui.label(bi_format!(
                "D10   {lo:.4}     D50   {mid:.4}\nD90   {hi:.4} µm   ·   按数量",
                "D10   {lo:.4}     D50   {mid:.4}\nD90   {hi:.4} µm   ·   By count"
            ));
            let peak = *r.histogram.iter().max().unwrap() as f32;
            let step = (r.settings.max_um - r.settings.min_um) / 10.;
            let (rect, resp) =
                ui.allocate_exact_size(Vec2::new(ui.available_width(), 76.), egui::Sense::hover());
            let dx = rect.width() / 10.;
            for (i, &n) in r.histogram.iter().enumerate() {
                let x = rect.min.x + dx * i as f32;
                let h = rect.height() * n as f32 / peak;
                ui.painter().rect_filled(
                    egui::Rect::from_min_size(Pos2::new(x, rect.max.y - h), Vec2::new(dx - 2., h)),
                    2.,
                    TEAL,
                );
            }
            if let Some(pt) = resp.hover_pos() {
                let i = (((pt.x - rect.min.x) / dx) as usize).min(9);
                let left = r.settings.min_um + i as f64 * step;
                resp.on_hover_text(bi_format!(
                    "{:.4} – {:.4} µm   {} 个",
                    "{:.4} – {:.4} µm   n = {}",
                    left,
                    left + step,
                    r.histogram[i]
                ));
            }
            ui.small(bi_format!(
                "{} – {} µm   ·   等宽 10 组",
                "{} – {} µm   ·   10 equal bins",
                r.settings.min_um,
                r.settings.max_um
            ));
            if ui.button(t("导出颗粒 CSV")).clicked() {
                if let Some(path) = rfd::FileDialog::new()
                    .set_file_name(format!("particles-p{}.csv", self.index))
                    .add_filter("CSV", &["csv"])
                    .save_file()
                {
                    if !path
                        .extension()
                        .is_some_and(|s| s.eq_ignore_ascii_case("csv"))
                    {
                        self.note = t("请选择 CSV 文件").into();
                        return;
                    }
                    self.note =
                        match std::fs::File::create_new(path).and_then(|f| r.csv(f, self.index)) {
                            Ok(()) => t("已导出颗粒 CSV").into(),
                            Err(e) => bi_format!("请指定新文件 · {e}", "Choose a new file · {e}"),
                        };
                }
            }
        } else {
            ui.label(t("没有符合当前条件的颗粒。"));
        }
    }
    fn profile_controls(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            ui.label(t("截线数"));
            egui::ComboBox::from_id_salt("count")
                .selected_text(self.count.to_string())
                .show_ui(ui, |ui| {
                    for n in [1, 3, 5, 7, 9] {
                        ui.selectable_value(&mut self.count, n, n.to_string());
                    }
                });
            ui.label(t("间距"));
            ui.add(
                egui::DragValue::new(&mut self.spacing)
                    .range(1..=999)
                    .suffix(" px"),
            );
        });
    }
    fn controls(&mut self, ui: &mut egui::Ui) {
        ui.spacing_mut().item_spacing = Vec2::new(7., 9.);
        self.quality_controls(ui);
        ui.add_enabled_ui(self.changes.is_empty(), |ui| {
            if (self.materials_open || self.grain_view)
                && self.calibration().ok().flatten().is_some()
            {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(t("当前视野")).color(accent()).strong());
                    ui.label(format!("{:.8} µm/px", self.calibration().unwrap().unwrap()));
                    ui.toggle_value(&mut self.expand_scale, t("调整标定"));
                });
                if !self.expand_scale {
                    return;
                }
            } else {
                ui.heading(RichText::new(t("比例尺标定")).color(accent()));
            }
            if let Some(b) = self.bar {
                ui.horizontal(|ui| {
                    ui.colored_label(accent(), format!("{:.6} px", b.edge(self.legacy).width_px));
                    ui.checkbox(&mut self.show_bar, t("显示端点"));
                });
                ui.horizontal(|ui| {
                    if ui
                        .add(
                            egui::TextEdit::singleline(&mut self.length)
                                .desired_width(96.)
                                .hint_text(t("标尺长度")),
                        )
                        .changed()
                    {
                        self.clear_auto();
                    }
                    ui.label("µm");
                    if ui.button(t("确认标定")).clicked() {
                        let um = self.length.trim().parse().unwrap_or_default();
                        if let Err(msg) = self.apply_bar(um) {
                            self.note = msg.into();
                        }
                    }
                });
                if ui
                    .checkbox(&mut self.legacy, t("复现旧版插值 (v0.8.0)"))
                    .changed()
                {
                    self.clear_auto();
                    self.grains = None;
                    self.clear_review();
                    self.material.grains = false;
                    self.selected_particle = None;
                    self.local_rows.clear();
                    self.picks.clear();
                }
                if !self.grain_view
                    && ui
                        .checkbox(&mut self.mask, t("排除顶部 16% 和标尺区"))
                        .changed()
                {
                    self.invalidate();
                }
            } else {
                ui.small(t("无可用标尺，请手动标定或用像素。"));
            }
            ui.small(if self.applied.is_some() {
                t("已标定 · 手动修改下方数值将覆盖标定")
            } else {
                t("手动比例尺 · 留空按像素测量")
            });
            ui.horizontal(|ui| {
                if ui
                    .add(
                        egui::TextEdit::singleline(&mut self.scale)
                            .hint_text(t("留空使用像素"))
                            .desired_width(143.),
                    )
                    .changed()
                {
                    self.applied = None;
                    self.material.independent = false;
                    self.invalidate();
                }
                ui.label("µm / px");
            });
        });
        ui.separator();
        ui.horizontal(|ui| {
            let prev = (self.grain_view, self.materials_open);
            for (i, label) in [t("ROI 与几何"), t("颗粒与晶界"), t("材料分析")]
                .iter()
                .enumerate()
            {
                if ui
                    .selectable_label(
                        if i == 2 {
                            self.materials_open
                        } else {
                            !self.materials_open && self.grain_view == (i == 1)
                        },
                        *label,
                    )
                    .clicked()
                {
                    if self.materials_open && i == 2 {
                        continue;
                    }
                    self.materials_open = i == 2;
                    self.grain_view = i == 1;
                    if self.materials_open {
                        self.tool = 7;
                    } else if self.tool >= 7 {
                        self.tool = 0;
                    }
                }
            }
            if prev != (self.grain_view, self.materials_open) {
                self.original = false;
                self.texture = None;
                self.pending.clear();
                self.picks.clear();
                self.note = if self.materials_open {
                    t("材料分析 · 先确认标尺与测量对象")
                } else if self.grain_view {
                    t("颗粒统计使用当前整张子图")
                } else {
                    t("已返回 ROI 与几何测量")
                }
                .into();
            }
        });
        if self.materials_open {
            self.material_controls(ui);
            return;
        }
        if self.grain_view {
            self.grain_controls(ui);
            return;
        }
        for (title, range) in [(t("局部分析"), 0..3), (t("几何测量"), 3..7)] {
            ui.heading(title);
            ui.horizontal_wrapped(|ui| {
                for k in range {
                    if ui.selectable_label(self.tool == k, t(TOOLS[k].0)).clicked() {
                        self.pending.clear();
                        self.tool = k;
                    }
                }
            });
        }
        if self.tool == 6 {
            self.profile_controls(ui);
        }
        ui.label(match self.tool {
            0 | 2 => t("点选两个对角。重画选区会清空排除框。"),
            1 | 5 => t("按顺序取点，再点闭合或按 Enter。"),
            4 => t("依次选三点，第二点为角的顶点。"),
            6 => t("垂直跨过单条亮带或暗带，两端留背景。"),
            _ => t("点选线段的两个端点。"),
        });
        ui.horizontal(|ui| {
            if ui.button(t("撤销")).clicked() {
                self.undo()
            }
            if ui
                .add_enabled(TOOLS[self.tool].2 == 0, egui::Button::new(t("闭合")))
                .clicked()
            {
                self.complete()
            }
            if ui.button(t("全图")).clicked() {
                if !self.region.points.is_empty() || !self.region.exclusions.is_empty() {
                    self.roi_history.push(self.region.clone());
                }
                self.region.points.clear();
                self.region.exclusions.clear();
                self.pending.clear();
                self.invalidate()
            }
        });
        ui.separator();
        ui.horizontal(|ui| {
            if ui.checkbox(&mut self.auto, t("自动阈值")).changed() {
                if !self.auto {
                    if let Some(r) = &self.result {
                        self.level = r.stats.threshold.to_string()
                    }
                }
                self.invalidate()
            }
            if ui.checkbox(&mut self.region.dark, t("暗色目标")).changed() {
                self.invalidate()
            }
        });
        if !self.auto
            && ui
                .add(egui::TextEdit::singleline(&mut self.level).hint_text(t("手动阈值")))
                .changed()
        {
            self.invalidate()
        }
        if ui
            .add_sized(
                [ui.available_width(), 34.],
                egui::Button::new(RichText::new(t("分析选区")).color(Color32::WHITE)).fill(TEAL),
            )
            .clicked()
        {
            if let Err(e) = self.analyze() {
                self.note = e.into()
            }
        }
        self.local_controls(ui);
        if let Some(r) = &self.result {
            let s = &r.stats;
            ui.label(
                RichText::new(format!("{:.6} %", s.percent))
                    .color(accent())
                    .size(23.),
            );
            ui.label(bi_format!(
                "目标 {} / 有效 {} px\n阈值 {}   ·   完整连通域 {}",
                "Target {} / Valid {} px\nThreshold {}   ·   Complete regions {}",
                s.target,
                s.valid,
                s.threshold,
                s.diameters.len()
            ));
            if let Some(a) = s.area {
                ui.label(bi_format!("目标面积 {a:.8} µm²", "Target area {a:.8} µm²"));
            }
            if ui.checkbox(&mut self.original, t("查看原图")).changed() {
                self.texture = None;
            }
        }
        if !self.records.is_empty() {
            ui.separator();
            ui.heading(t("测量记录"));
            if let (Some(frame), Ok(scale)) = (&self.frame, self.calibration()) {
                for (i, (q, r, previous)) in self.records.iter_mut().enumerate().rev() {
                    let unit = match q.kind.as_str() {
                        "angle" => "°",
                        "area" if scale.is_some() => "µm²",
                        "area" => "px²",
                        _ if scale.is_some() => "µm",
                        _ => "px",
                    };
                    if *previous != scale {
                        let Ok(v) = q.read(frame, scale) else {
                            ui.label(t("比例尺超出范围"));
                            continue;
                        };
                        *r = v;
                        *previous = scale;
                    }
                    {
                        let label = t(TOOLS.iter().find(|x| x.1 == q.kind).unwrap().0);
                        ui.label(format!("{}  {}   {:.8} {}", i + 1, label, r.value, unit));
                        if !r.sections.is_empty() {
                            ui.small(bi_format!(
                                "有效截线  {}/{}",
                                "Valid profiles  {}/{}",
                                r.sections.iter().flatten().count(),
                                r.sections.len()
                            ));
                        }
                    }
                }
            }
        }
    }
    fn complete(&mut self) {
        if let Err(e) = self.finish() {
            self.note = match (self.tool, e) {
                (12,_)=>lang("请跨过至少两层，起止留背景并检查步距与界面清晰度","Cross two or more layers with background at both ends. Check spacing and edges.").into(),(11, _) => lang(
                    "请按膜厚方向依次取点，至少三个界面",
                    "Pick at least three interfaces in order",
                )
                .into(),
                (7 | 10, "outside") => t("截线超出图像，请调整起止点").into(),
                (7 | 10, "short") => t("请延长截线并在膜层两侧保留背景").into(),
                (10, "scan range") => t("沿膜层方向延长扫描或增加步距，最多 4096 条").into(),
                (7 | 10, _) => t("未找到清晰的单层边界，请重新取点或手动测厚").into(),
                _ => bi_format!("请检查取点  ·  {e}", "Check points · {e}"),
            };
            self.pending.pop();
        }
    }
    fn undo(&mut self) {
        if self.pending.pop().is_some() {
            return;
        }
        if self.tool >= 3 {
            if self.materials_open {
                if let Some(i) = self.records.iter().rposition(|(q, _, _)| {
                    matches!(
                        q.kind.as_str(),
                        "film_manual" | "film" | "intercept" | "scan" | "layers" | "stack"
                    )
                }) {
                    self.records.remove(i);
                    self.forget_reference(i);
                    self.material.independent = false;
                }
            } else {
                self.material.independent = false;
                self.records.pop();
                self.forget_reference(self.records.len());
            }
        } else {
            if let Some(prev) = self.roi_history.pop() {
                self.region.points = prev.points;
                self.region.exclusions = prev.exclusions;
            } else if self.region.exclusions.pop().is_none() {
                self.region.points.clear()
            }
            self.invalidate();
        }
    }
    fn canvas(&mut self, ui: &mut egui::Ui) {
        let Some(f) = &self.frame else {
            ui.vertical_centered(|ui| {
                ui.add_space(ui.available_height() * 0.34);
                ui.label(
                    RichText::new(t("M I C R O S C O P Y     /     工作区"))
                        .color(accent())
                        .strong(),
                );
                ui.add_space(12.);
                ui.heading(
                    RichText::new(t("拖入一张或多张显微图像"))
                        .color(ink())
                        .size(25.),
                );
                ui.add_space(8.);
                ui.label(t("单图测量与轮廓修正    ·    多视野分析与分组对比"));
                ui.small(t(
                    "PNG、TIFF、BMP、JPEG     ·     支持 .lijn 和 Python .liji 项目",
                ));
            });
            return;
        };
        if self.texture.is_none() {
            let overlay;
            let rgb = if self.original {
                &f.rgb
            } else if self.grain_view {
                if let Some(err) = self.error_overlay() {
                    err
                } else if let Some(a) = &self.grains {
                    overlay = a.overlay(f);
                    &overlay
                } else {
                    &f.rgb
                }
            } else {
                self.result.as_ref().map_or(&f.rgb, |r| &r.overlay)
            };
            let limit = ui.ctx().input(|i| i.max_texture_side).min(8192);
            let step = f.w.max(f.h).div_ceil(limit).max(1);
            let img = if step == 1 {
                egui::ColorImage::from_rgb([f.w, f.h], rgb)
            } else {
                let mut buf = vec![];
                for row in rgb.chunks_exact(f.w * 3).step_by(step) {
                    for p in row.as_chunks::<3>().0.iter().step_by(step) {
                        buf.extend_from_slice(p)
                    }
                }
                egui::ColorImage::from_rgb([f.w.div_ceil(step), f.h.div_ceil(step)], &buf)
            };
            self.texture = Some(
                ui.ctx()
                    .load_texture("frame", img, egui::TextureOptions::NEAREST),
            );
        }
        let tex = self.texture.as_ref().unwrap().id();
        let size = Vec2::new(f.w as f32, f.h as f32);
        let fit = (ui.available_width() / size.x).min(ui.available_height() / size.y);
        if ui.ui_contains_pointer() {
            let wheel = ui.input(|i| {
                if i.modifiers.alt {
                    i.raw_scroll_delta.y
                } else {
                    0.
                }
            });
            if wheel != 0. {
                self.zoom = (self.zoom * (wheel * 0.004).exp()).clamp(1., 16.);
            }
        }
        let draw = size * fit * self.zoom;
        let viewport = ui.available_size();
        let mut clicked = None;
        egui::ScrollArea::both().show(ui, |ui| {
            let (stage, _) = ui.allocate_exact_size(draw.max(viewport), egui::Sense::hover());
            let rect = egui::Rect::from_center_size(stage.center(), draw);
            let response = ui.interact(rect, ui.id().with("micrograph"), egui::Sense::click());
            let painter = ui.painter_at(rect);
            painter.image(
                tex,
                rect,
                egui::Rect::from_min_max(Pos2::ZERO, Pos2::new(1., 1.)),
                Color32::WHITE,
            );
            let pos = |v: Point| {
                rect.min + Vec2::new(v[0] as f32 * draw.x / size.x, v[1] as f32 * draw.y / size.y)
            };
            let trace = |p: &[Point], close: bool, color| {
                for pair in p.windows(2) {
                    painter.line_segment([pos(pair[0]), pos(pair[1])], Stroke::new(1.8_f32, color));
                }
                if close && !p.is_empty() {
                    painter.line_segment(
                        [pos(*p.last().unwrap()), pos(p[0])],
                        Stroke::new(1.8_f32, color),
                    );
                }
                for &point in p {
                    painter.circle_filled(pos(point), 3., color);
                }
            };
            if !self.grain_view {
                trace(&self.region.points, true, GOLD);
                for p in &self.region.exclusions {
                    trace(p, true, Color32::LIGHT_RED)
                }
                for (q, r, _) in &self.records {
                    if q.kind == "stack" {
                        let layers = crate::geometry::layer_count(r).max(1);
                        let step = (r.sections.len() / layers).div_ceil(100).max(1);
                        for row in r.sections.chunks(layers).step_by(step) {
                            for (j, pair) in row.iter().flatten().enumerate() {
                                painter.line_segment(
                                    [pos(pair[0]), pos(pair[1])],
                                    Stroke::new(
                                        1.5_f32,
                                        if j % 2 == 0 {
                                            GOLD
                                        } else {
                                            Color32::LIGHT_GREEN
                                        },
                                    ),
                                );
                            }
                        }
                    } else if q.kind == "layers" {
                        for (j, pair) in r.sections.iter().flatten().enumerate() {
                            trace(
                                pair,
                                false,
                                if j % 2 == 0 {
                                    GOLD
                                } else {
                                    Color32::LIGHT_GREEN
                                },
                            );
                            painter.text(
                                pos(pair[0]).lerp(pos(pair[1]), 0.5) + Vec2::new(6., 0.),
                                egui::Align2::LEFT_CENTER,
                                format!("L{}", j + 1),
                                egui::FontId::proportional(12.),
                                Color32::WHITE,
                            );
                        }
                    } else if q.kind == "scan" {
                        let mut prev: Option<[Point; 2]> = None;
                        for pair in &r.sections {
                            if let Some([a, b]) = *pair {
                                if let Some([x, y]) = prev {
                                    trace(&[x, a], false, GOLD);
                                    trace(&[y, b], false, Color32::LIGHT_GREEN);
                                }
                            }
                            prev = *pair;
                        }
                        trace(&q.points[..2], false, Color32::WHITE);
                    } else {
                        for pair in r.sections.iter().flatten() {
                            trace(pair, false, GOLD)
                        }
                        trace(&q.points, q.kind == "area", Color32::LIGHT_GREEN)
                    }
                }
            }
            if let Some(b) = self.bar.filter(|_| self.show_bar) {
                let edge = b.edge(self.legacy);
                let y = b.row as f64 + 0.5;
                let (a, z) = (edge.left + 0.5, edge.right + 0.5);
                trace(&[[a, y], [z, y]], false, GOLD);
                for x in [a, z] {
                    trace(&[[x, y - 12.], [x, y + 12.]], false, GOLD);
                }
            }
            trace(&self.pending, false, Color32::WHITE);
            if self.grain_view {
                if self.contact_overlay {
                    if let Some(a) = &self.grains {
                        spatial::links(a, |p, q, gap| {
                            painter.line_segment(
                                [pos(p), pos(q)],
                                Stroke::new(1.5_f32, if gap { Color32::LIGHT_BLUE } else { GOLD }),
                            );
                        });
                    }
                }
                if let Some(p) = self
                    .selected_particle
                    .and_then(|k| self.grains.as_ref()?.report.particles.get(k))
                {
                    let [x, y] = p.center_xy;
                    let center = pos([x + 0.5, y + 0.5]);
                    if self.locate {
                        ui.scroll_to_rect(
                            egui::Rect::from_center_size(center, Vec2::splat(8.)),
                            Some(egui::Align::Center),
                        );
                        self.locate = false;
                    }
                    let radius = (p.shape.max_feret_um / self.grains.as_ref().unwrap().report.scale)
                        as f32
                        * draw.x
                        / size.x
                        * 0.55
                        + 4.;
                    painter.circle_stroke(center, radius, Stroke::new(2_f32, GOLD));
                    painter.text(
                        center + Vec2::new(0., -radius),
                        egui::Align2::CENTER_BOTTOM,
                        format!("#{}", p.mask_index),
                        egui::FontId::proportional(15.),
                        GOLD,
                    );
                }
                let start = usize::from(
                    matches!(self.mode, Tool::Split | Tool::Redraw) && !self.picks.is_empty(),
                );
                let start = if self.mode == Tool::Transfer {
                    self.picks.len().min(2)
                } else {
                    start
                };
                trace(&self.picks[..start], false, GOLD);
                trace(&self.picks[start..], false, Color32::LIGHT_RED);
                if response.clicked() && self.mode != Tool::Inspect {
                    if let Some(pt) = response.interact_pointer_pos() {
                        clicked = Some([
                            (pt.x as f64 - rect.min.x as f64) * f.w as f64 / draw.x as f64,
                            (pt.y as f64 - rect.min.y as f64) * f.h as f64 / draw.y as f64,
                        ]);
                    }
                }
            }
            if self.grain_view {
                if let (Some(result), Some(pt)) = (&self.grains, response.hover_pos()) {
                    let frac = (pt - rect.min) / draw;
                    let x = ((frac.x * f.w as f32) as usize).min(f.w - 1);
                    let y = ((frac.y * f.h as f32) as usize).min(f.h - 1);
                    let id = result.labels[y * f.w + x] as usize;
                    let list = &result.report.particles;
                    if id > 0 {
                        if let Ok(k) = list.binary_search_by_key(&(id - 1), |p| p.mask_index) {
                            let p = &list[k];
                            if response.clicked() && self.mode == Tool::Inspect {
                                self.selected_particle = Some(k);
                                self.reveal = true;
                                self.table_open = true;
                                ui.ctx().request_repaint();
                            }
                            response.on_hover_text(format!(
                                "ID {}  ·  {:.6} µm  ·  {} px²",
                                id - 1,
                                p.diameter_um,
                                p.area_px
                            ));
                        }
                    }
                }
            } else if response.clicked() {
                if let Some(pt) = response.interact_pointer_pos() {
                    clicked = Some([
                        (pt.x as f64 - rect.min.x as f64) * f.w as f64 / draw.x as f64,
                        (pt.y as f64 - rect.min.y as f64) * f.h as f64 / draw.y as f64,
                    ]);
                }
            }
        });
        if let Some(pt) = clicked {
            if self.grain_view {
                self.picks.push(pt);
                let n = match self.mode {
                    Tool::Exclude => 1,
                    Tool::Merge => 2,
                    Tool::Split => 3,
                    _ => 0,
                };
                if self.picks.len() == n {
                    self.correct();
                }
                return;
            }
            if self.tool == 9
                && !self
                    .crossings
                    .trim()
                    .parse::<usize>()
                    .is_ok_and(|x| x <= 1_000_000)
            {
                self.note = t("先输入实际晶界交点数，再绘制截线").into();
                return;
            }
            self.pending.push(pt);
            if self.pending.len() == TOOLS[self.tool].2 {
                self.complete()
            }
        }
    }
}
#[derive(Default)]
struct Workspace {
    summary_cache: Option<batch::Cached>,
    hide_browser: bool,
    recovery: session::Recovery,
    workers: Vec<worker::Job>,
    stopped: bool,
    project: Option<PathBuf>,
    pending_open: Option<PathBuf>,
    ask_close: bool,
    closing: bool,
    comparison_test: Option<PathBuf>,
    preview_ticks: u8,
    compare: bool,
    common: String,
    status: String,
    queue: std::collections::VecDeque<usize>,
    failures: Vec<String>,
    views: Vec<Lab>,
    active: usize,
}
impl Workspace {
    fn open(&mut self, path: PathBuf) {
        if path
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("lijn") || e.eq_ignore_ascii_case("liji"))
        {
            self.request_open(path);
            return;
        }
        let path = path.canonicalize().unwrap_or(path);
        if self.views.iter().any(|v| v.file.as_ref() == Some(&path)) {
            self.failures.push(t("文件已在列表中").into());
            return;
        }

        match Frame::load(&path) {
            Ok(frame) => {
                if self.views.iter().any(|v| {
                    v.index == 0
                        && v.file
                            .as_ref()
                            .is_some_and(|p| p.is_relative() && p.file_name() == path.file_name())
                        && v.frame.as_ref().is_some_and(|original| {
                            original.bounds() == frame.bounds()
                                && original.bits == frame.bits
                                && original.rgb == frame.rgb
                                && original.gray == frame.gray
                        })
                }) {
                    self.failures.push(t("相同图像已包含在项目中").into());
                    return;
                }
                let boxes = frame.split();
                let split = boxes.len() > 1 || boxes[0] != frame.bounds();
                let mut views = vec![];
                if split {
                    for (i, &bounds) in boxes.iter().enumerate() {
                        views.push(Lab::view(
                            path.clone(),
                            frame.crop(bounds),
                            bounds,
                            i + 1,
                            true,
                        ));
                    }
                }
                let full = frame.bounds();
                views.insert(0, Lab::view(path, frame, full, 0, !split));
                if self.views[0].file.is_none() {
                    self.views.clear();
                } else {
                    self.views[self.active].texture = None;
                    self.views[self.active].studio.release_cache();
                }
                self.active = self.views.len() + usize::from(split);
                let number = self.views.iter().filter(|v| v.index == 0).count() + 1;
                for v in &mut views {
                    v.group = if v.index == 0 {
                        bi_format!("样品 {number}", "Sample {number}")
                    } else {
                        bi_format!("样品 {number} P{}", "Sample {number} P{}", v.index)
                    };
                }
                self.views.extend(views);
                self.status.clear();
            }
            Err(e) => self.failures.push(format!("{} · {e}", path.display())),
        }
    }
    fn recrop(&mut self, index: usize, bounds: Bounds) -> Result<(), &'static str> {
        let view = &self.views[index];
        if view.index == 0
            || !view.changes.is_empty()
            || !view.records.is_empty()
            || !view.pending.is_empty()
            || !view.picks.is_empty()
        {
            return Err(t("请先完成取点并撤销已有手动记录，再调整边界"));
        }
        let full = self
            .views
            .iter()
            .find(|v| v.file == view.file && v.index == 0)
            .and_then(|v| v.frame.as_ref())
            .ok_or(t("缺少原图"))?;
        let [a, b, c, d] = bounds;
        if a >= b || b > full.h || c >= d || d > full.w {
            return Err(t("边界超出图像或范围为空"));
        }
        for v in &self.views {
            if v.file == view.file && v.index > 0 && v.index != view.index {
                let [r, bottom, x, y] = v.bounds;
                if a < bottom && b > r && c < y && d > x {
                    return Err(t("边界会覆盖其他面板，请先调整相邻面板"));
                }
            }
        }
        if view.bounds == bounds {
            return Ok(());
        }
        let mut replacement = Lab::view(
            view.file.clone().unwrap(),
            full.crop(bounds),
            bounds,
            view.index,
            true,
        );
        replacement.group = view.group.clone();
        replacement.specimen = view.specimen.clone();
        replacement.included = view.included;
        replacement.settings = view.settings;
        replacement.legacy = view.legacy;
        replacement.note = t("边界已修改，请重新核对标尺和选区").into();
        self.views[index] = replacement;
        Ok(())
    }
    fn save_crops(&self, dir: &std::path::Path) -> Result<(), String> {
        let folder = dir.join(format!(
            "{}-panels",
            self.views[self.active]
                .file
                .as_ref()
                .and_then(|p| p.file_stem())
                .unwrap_or_default()
                .to_string_lossy()
        ));
        std::fs::create_dir(&folder)
            .map_err(|e| bi_format!("请选择空位置 · {e}", "Choose a new location · {e}"))?;
        for view in self
            .views
            .iter()
            .filter(|v| v.index > 0 && v.file == self.views[self.active].file)
        {
            let path = folder.join(format!("p{:02}.png", view.index));
            view.frame.as_ref().unwrap().save_png(&path).map_err(|e| {
                bi_format!(
                    "子图 {} 导出失败 · {e}",
                    "Panel {} export failed · {e}",
                    view.index
                )
            })?;
        }
        Ok(())
    }
}
impl eframe::App for Workspace {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if self.wait_interactive(ctx) {
            return;
        }
        self.pump();
        let busy = self.busy();
        if busy {
            ctx.request_repaint_after(std::time::Duration::from_millis(35));
        }

        if !busy {
            if let Some(dir) = &self.comparison_test {
                self.preview_ticks += 1;
                if self.preview_ticks == 3 {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                }
                let shot = ctx.input(|i| {
                    i.events.iter().find_map(|e| match e {
                        egui::Event::Screenshot { image, .. } => Some(image.clone()),
                        _ => None,
                    })
                });
                if shot.is_some() || self.preview_ticks >= 15 {
                    if let Some(im) = shot {
                        let raw: Vec<u8> = im.pixels.iter().flat_map(|p| p.to_array()).collect();
                        image::save_buffer(
                            dir.join("preview.png"),
                            &raw,
                            im.width() as u32,
                            im.height() as u32,
                            image::ColorType::Rgba8,
                        )
                        .unwrap();
                    }
                    if dir.join("save.flag").exists() {
                        self.save_project(&dir.join("analysis.lijn")).unwrap();
                        let template = dir.join("parameters.lijit");
                        let settings = if dir.join("input.lijit").exists() {
                            liji_project::read_template(&dir.join("input.lijit")).unwrap()
                        } else {
                            self.views[self.active].settings
                        };
                        liji_project::write_template(&template, settings).unwrap();
                    }
                    self.export_set(dir).unwrap();
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
                ctx.request_repaint();
            }
        }
        if !busy {
            let files: Vec<_> = ctx.input(|i| {
                i.raw
                    .dropped_files
                    .iter()
                    .filter_map(|f| f.path.clone())
                    .collect()
            });
            for path in files {
                self.open(path);
            }
        }
        if !self.closing
            && self.views[0].frame.is_some()
            && ctx.input(|i| i.viewport().close_requested())
        {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.queue.clear();
            self.stopped = busy;
            self.pending_open = None;
            self.ask_close = true;
        }
        if !busy {
            self.project_prompt(ctx);
            self.auto_checkpoint(ctx);
        }
        egui::TopBottomPanel::top("identity")
            .frame(egui::Frame::new().inner_margin(9).fill(INK))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.add_space(6.);
                    let (tile, _) = ui.allocate_exact_size(Vec2::splat(29.), egui::Sense::hover());
                    let mint = Color32::from_rgb(99, 227, 205);
                    let pen = ui.painter();
                    pen.circle_stroke(tile.center(), 13., Stroke::new(1.6_f32, mint));
                    for (x, y, r) in [(-4., -3., 4.), (5., -2., 2.5), (1., 6., 3.)] {
                        pen.circle_filled(tile.center() + Vec2::new(x, y), r, mint);
                    }
                    ui.label(
                        RichText::new("Liji Next")
                            .color(Color32::WHITE)
                            .strong()
                            .size(21.),
                    );
                    ui.colored_label(mint, concat!("v", env!("CARGO_PKG_VERSION")));
                    ui.add_space(12.);
                    if ui.available_width() > 860. {
                        ui.colored_label(
                            Color32::from_rgb(201, 219, 232),
                            lang("显微图像分析工作台", "Microscopy workbench"),
                        );
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        self.preferences(ui);
                        let v = &self.views[self.active];
                        if let Some(f) = &v.frame {
                            ui.colored_label(
                                mint,
                                v.calibration()
                                    .ok()
                                    .flatten()
                                    .map_or(t("未标定").into(), |x| format!("{x:.8} µm/px")),
                            );
                            ui.colored_label(
                                Color32::WHITE,
                                format!("{} × {}   ·   {} bit", f.w, f.h, f.bits),
                            );
                        }
                    });
                });
            });
        egui::TopBottomPanel::top("nav")
            .frame(egui::Frame::new().inner_margin(10).fill(surface()))
            .show(ctx, |ui| {
                ui.horizontal_wrapped(|ui| {
                    if let Some(name) = self.project.as_ref().and_then(|p| p.file_name()) {
                        ui.add_sized(
                            [120., 28.],
                            egui::Label::new(name.to_string_lossy().to_string()).truncate(),
                        )
                        .on_hover_text(name.to_string_lossy().to_string());
                        ui.colored_label(
                            if self.recovery.failed {
                                Color32::DARK_RED
                            } else {
                                accent()
                            },
                            t(self.recovery.label),
                        )
                        .on_hover_text(t(
                            "每 30 秒检查一次，草稿和上一版保存在项目旁的 .recovery 目录",
                        ));
                    }
                    ui.separator();
                    if ui
                        .add_enabled(
                            !busy,
                            egui::Button::new(
                                RichText::new(t("＋ 添加图像")).color(Color32::WHITE),
                            )
                            .fill(TEAL),
                        )
                        .clicked()
                    {
                        if let Some(paths) = rfd::FileDialog::new()
                            .add_filter("Image", &["png", "tif", "tiff", "bmp", "jpg", "jpeg"])
                            .pick_files()
                        {
                            for p in paths {
                                self.open(p);
                            }
                        }
                    }
                    if !busy {
                        self.project_controls(ui);
                    }
                    if ctx.screen_rect().width() >= 1100.
                        && self.views[self.active].frame.is_some()
                        && !self.compare
                        && !self.views[self.active].studio.open
                        && ui.button(lang("视野栏", "Fields")).clicked()
                    {
                        self.hide_browser = !self.hide_browser;
                    }
                    ui.separator();
                    ui.selectable_value(&mut self.compare, false, t("图像测量"));
                    ui.selectable_value(&mut self.compare, true, t("批量与对比"));
                    if self.compare || busy {
                        return;
                    }
                    if self
                        .views
                        .iter()
                        .any(|v| v.file == self.views[self.active].file && v.index > 0)
                        && ui.button(t("导出子图")).clicked()
                    {
                        if let Some(dir) = rfd::FileDialog::new().pick_folder() {
                            self.views[self.active].note = match self.save_crops(&dir) {
                                Ok(()) => t("已保存子图 PNG").into(),
                                Err(e) => e,
                            };
                        }
                    }
                    let view = &mut self.views[self.active];
                    if ui
                        .add(
                            egui::Button::new(RichText::new(t("论文图表")).color(Color32::WHITE))
                                .fill(TEAL),
                        )
                        .clicked()
                    {
                        view.export_material_dialog();
                    }
                    if ui.button(t("导出 JSON")).clicked() {
                        if let Err(e) = view.export() {
                            view.note = e
                        }
                    }
                    if ui
                        .button(t("适应"))
                        .on_hover_text(lang(
                            "F 适应画布 · Alt + 滚轮缩放",
                            "F to fit · Alt + wheel to zoom",
                        ))
                        .clicked()
                    {
                        view.zoom = 1.
                    }
                    ui.add(
                        egui::Slider::new(&mut view.zoom, 1.0..=16.0)
                            .logarithmic(true)
                            .suffix("×"),
                    );
                });
            });
        if busy {
            self.compare = true;
        }
        if !self.failures.is_empty() {
            egui::TopBottomPanel::top("errors").show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.colored_label(warn(), t(&self.failures[0]));
                    if ui
                        .button(bi_format!(
                            "知道了 ({})",
                            "Dismiss ({})",
                            self.failures.len()
                        ))
                        .clicked()
                    {
                        self.failures.remove(0);
                    }
                });
            });
        }
        if self.compare {
            egui::CentralPanel::default()
                .frame(egui::Frame::new().fill(tint()).inner_margin(15))
                .show(ctx, |ui| {
                    egui::ScrollArea::both().show(ui, |ui| self.dashboard(ui, busy));
                });
            return;
        }
        let browsing = self.field_browser(ctx);
        if self.views.len() > 1 {
            egui::TopBottomPanel::top("panels").show(ctx, |ui| {
                ui.horizontal(|ui| {
                    if browsing {
                        return;
                    }
                    let prev = self.active;
                    egui::ComboBox::from_id_salt("field")
                        .width(340.)
                        .selected_text(self.views[prev].title())
                        .show_ui(ui, |ui| {
                            for (i, v) in self.views.iter().enumerate() {
                                ui.selectable_value(&mut self.active, i, v.title());
                            }
                        });
                    if ui
                        .add_enabled(self.active > 0, egui::Button::new(t("上一张")))
                        .clicked()
                    {
                        self.active -= 1;
                    }
                    if ui
                        .add_enabled(
                            self.active + 1 < self.views.len(),
                            egui::Button::new(t("下一张")),
                        )
                        .clicked()
                    {
                        self.active += 1;
                    }
                    if prev != self.active {
                        self.views[prev].texture = None;
                        self.views[prev].studio.release_cache();
                    }
                    ui.colored_label(accent(), &self.views[self.active].group);
                });
                if self.views[self.active].index > 0 {
                    ui.collapsing(
                        t("复核子图边界 · 原图坐标，终点不含"),
                        |ui| {
                            ui.horizontal_wrapped(|ui| {
                                let v = &mut self.views[self.active];
                                for (name, value) in [t("起行"), t("止行"), t("起列"), t("止列")]
                                    .into_iter()
                                    .zip(&mut v.draft)
                                {
                                    ui.label(name);
                                    ui.add(egui::DragValue::new(value));
                                }
                                if ui.button(t("还原输入")).clicked() {
                                    v.draft = v.bounds;
                                }
                                let draft = v.draft;
                                if ui.button(t("应用并重置标定和分析")).clicked() {
                                    if let Err(e) = self.recrop(self.active, draft) {
                                        self.failures.push(e.into());
                                    }
                                }
                            });
                        },
                    );
                }
            });
        }
        self.views[self.active].render(ctx);
    }
}
impl Lab {
    fn title(&self) -> String {
        let file = self
            .file
            .as_ref()
            .and_then(|p| p.file_name())
            .unwrap_or_default()
            .to_string_lossy();
        if self.index == 0 {
            bi_format!("{file} · 整图", "{file} · Full image")
        } else {
            format!("{file} · P{}", self.index)
        }
    }
    fn render(&mut self, ctx: &egui::Context) {
        if self.studio.open {
            self.studio_panel(ctx)
        } else {
            if self.grain_view && !ctx.wants_keyboard_input() {
                if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
                    self.picks.clear();
                }
                if ctx.input(|i| i.modifiers.command && i.key_pressed(egui::Key::Z)) {
                    self.undo_grain();
                }
                if matches!(self.mode, Tool::Add | Tool::Redraw | Tool::Transfer)
                    && ctx.input(|i| i.key_pressed(egui::Key::Enter))
                {
                    self.correct();
                }
            }
            if !self.grain_view && !ctx.wants_keyboard_input() {
                if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
                    self.pending.clear()
                }
                if ctx.input(|i| i.key_pressed(egui::Key::Enter)) && TOOLS[self.tool].2 == 0 {
                    self.complete()
                }
                if ctx.input(|i| i.modifiers.command && i.key_pressed(egui::Key::Z)) {
                    self.undo()
                }
            }
            egui::TopBottomPanel::bottom("status").show(ctx, |ui| {
                ui.horizontal(|ui| {
                    if let Some(f) = &self.frame {
                        ui.label(format!("{} × {}   {} bit", f.w, f.h, f.bits));
                        ui.separator();
                    }
                    ui.label(t(&self.note));
                });
            });
            self.measurements_bar(ctx);
            if self.grain_view && self.table_open {
                self.morphology_table(ctx);
            }
            egui::SidePanel::right("measure")
                .default_width(374.)
                .width_range(330.0..=485.)
                .resizable(true)
                .frame(egui::Frame::new().inner_margin(16).fill(surface()))
                .show(ctx, |ui| {
                    egui::ScrollArea::vertical().show(ui, |ui| {
                        ui.add_enabled_ui(self.frame.is_some(), |ui| self.controls(ui));
                    });
                });
            egui::CentralPanel::default()
                .frame(
                    egui::Frame::new()
                        .inner_margin(12)
                        .fill(if self.frame.is_some() {
                            Color32::from_rgb(29, 44, 58)
                        } else {
                            tint()
                        }),
                )
                .show(ctx, |ui| self.canvas(ui));
        }
        if let Some(dir) = &self.smoke {
            let dir = dir.clone();
            self.ticks += 1;
            if self.ticks == 2 {
                if let Ok(text) = std::fs::read_to_string(dir.join("calibration.txt")) {
                    self.apply_bar(text.trim().parse().unwrap()).unwrap();
                    self.mask = true;
                    if dir.join("particles.flag").exists() {
                        self.grain_view = true;
                        if dir.join("enhance.flag").exists() {
                            self.settings.geodesic = true;
                        }
                        self.measure_grains().unwrap();
                        if dir.join("recommend.flag").exists() {
                            self.start_recommended().unwrap();
                            self.finish_job().unwrap();
                        }
                        if dir.join("reference.png").exists() {
                            self.validate_png(&dir.join("reference.png")).unwrap();
                        }
                        let a = self.grains.as_ref().unwrap();
                        a.report
                            .csv(
                                std::fs::File::create_new(dir.join("particles.csv")).unwrap(),
                                self.index,
                            )
                            .unwrap();
                    }
                }
                if let Ok(raw) = std::fs::read(dir.join("scan.json")) {
                    let q: Query = serde_json::from_slice(&raw).unwrap();
                    if q.kind == "stack" {
                        self.spacing = q.spacing as usize;
                    }
                    let factor = self.calibration().unwrap();
                    let r = q.read(self.frame.as_ref().unwrap(), factor).unwrap();
                    self.records.push((q, r, factor));
                }
                if dir.join("dark.flag").exists() {
                    self.region.dark = true;
                }
                self.analyze().unwrap();
                if dir.join("materials.flag").exists() {
                    if dir.join("enhance.flag").exists() {
                        self.note = t("晶界增强 · 橙色为候选接触界，青色为外缘").into();
                    }
                    self.grain_view = dir.join("enhance.flag").exists();
                    self.materials_open = !self.grain_view;
                    self.texture = None;
                    self.tool = if dir.join("scan.json").exists() {
                        10
                    } else {
                        7
                    };
                    if dir.join("spatial.flag").exists() {
                        self.grain_view = true;
                        self.materials_open = false;
                        self.contact_overlay = true;
                    }
                    if self.records.iter().any(|(q, ..)| q.kind == "layers") {
                        self.tool = 11;
                    }
                    if self.records.iter().any(|(q, ..)| q.kind == "stack") {
                        self.tool = 12;
                    }
                    if dir.join("table.flag").exists() {
                        self.table_open = true;
                        self.grain_view = true;
                        self.materials_open = false;
                        self.selected_particle = Some(0);
                        self.reveal = true;
                    }
                    self.save_materials(&dir).unwrap();
                    if dir.join("studio.flag").exists() {
                        self.smoke_studio(&dir).unwrap();
                    }
                }
            }
            if dir.join("materials.flag").exists() {
                if self.ticks == 5 {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(Default::default()));
                }
                let shot = ctx.input(|i| {
                    i.events.iter().find_map(|e| match e {
                        egui::Event::Screenshot { image, .. } => Some(image.clone()),
                        _ => None,
                    })
                });
                if let Some(im) = shot {
                    let raw: Vec<u8> = im.pixels.iter().flat_map(|p| p.to_array()).collect();
                    image::save_buffer(
                        dir.join("preview.png"),
                        &raw,
                        im.width() as u32,
                        im.height() as u32,
                        image::ColorType::Rgba8,
                    )
                    .unwrap();
                }
            }
            if self.ticks
                == if dir.join("materials.flag").exists() {
                    12
                } else {
                    5
                }
            {
                let s = &self.result.as_ref().unwrap().stats;
                std::fs::write(
                    dir.join("view.json"),
                    serde_json::to_vec(&serde_json::json!({
                        "index":self.index, "bounds":self.bounds,"scale":self.region.scale,
                        "area":s.area,"target":s.target
                    }))
                    .unwrap(),
                )
                .unwrap();
                std::fs::write(
                    dir.join("ui-ok.txt"),
                    format!("{} {} {}", s.threshold, s.valid, s.target),
                )
                .unwrap();
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
            ctx.request_repaint();
        }
    }
}
pub fn start(path: Option<PathBuf>) -> eframe::Result<()> {
    let smoke = if path.as_deref() == Some(std::path::Path::new("--ui-test")) {
        std::env::args_os().nth(2).map(PathBuf::from)
    } else {
        None
    };
    let opts = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1280., 830.])
            .with_min_inner_size([790., 515.]),
        ..Default::default()
    };
    eframe::run_native(
        "Liji Next",
        opts,
        Box::new(move |cc| {
            let ctx = &cc.egui_ctx;
            let mut fonts = egui::FontDefinitions::default();
            if let Some(buf) = liji_export::font_bytes().next() {
                fonts
                    .font_data
                    .insert("zh".into(), egui::FontData::from_owned(buf).into());
                fonts
                    .families
                    .get_mut(&egui::FontFamily::Proportional)
                    .unwrap()
                    .push("zh".into());
                ctx.set_fonts(fonts);
            }
            workbench::configure(ctx, smoke.as_deref());
            ctx.style_mut_of(egui::Theme::Light, |style| {
                style.spacing.item_spacing = Vec2::new(10., 7.);
                style.spacing.interact_size.y = 32.;
                style.visuals.faint_bg_color = Color32::from_rgb(241, 246, 250);
                style.visuals.extreme_bg_color = Color32::from_rgb(246, 249, 252);
                style.visuals.widgets.inactive.fg_stroke.color = INK;
                style.visuals.widgets.inactive.corner_radius = egui::CornerRadius::same(6);
                style.visuals.widgets.hovered.corner_radius = egui::CornerRadius::same(6);

                style.visuals.widgets.noninteractive.fg_stroke.color = INK;
                style.visuals.widgets.inactive.weak_bg_fill = Color32::from_rgb(226, 236, 242);
                style.visuals.widgets.hovered.weak_bg_fill = Color32::from_rgb(193, 225, 225);
                style.spacing.button_padding = Vec2::new(10., 7.);
                style.visuals.selection.bg_fill = Color32::from_rgb(164, 226, 214);
                style.visuals.selection.stroke.color = INK;
                style.visuals.panel_fill = Color32::from_rgb(235, 242, 245);
                for font in style.text_styles.values_mut() {
                    font.size += 2.;
                }
            });
            let mut app = Workspace {
                views: vec![Lab::empty()],
                active: 0,
                ..Default::default()
            };
            if let Some(dir) = smoke {
                app.closing = true;
                if dir.join("legacy.flag").exists() {
                    let rev = if dir.join("draft.flag").exists() {
                        1
                    } else if dir.join("previous.flag").exists() {
                        2
                    } else {
                        0
                    };
                    app = legacy::import_revision(&dir.join("python.liji"), rev).unwrap();
                    app.closing = true;
                    app.compare = true;
                    for (i, v) in app.views.iter().enumerate() {
                        if v.included && v.grains.is_none() {
                            app.queue.push_back(i)
                        }
                    }
                    app.comparison_test = Some(dir);
                    return Ok(Box::new(app));
                }
                if dir.join("restore.flag").exists() {
                    app.recover(&dir.join("analysis.lijn")).unwrap();
                    app.closing = true;
                    app.comparison_test = Some(dir);
                    return Ok(Box::new(app));
                }
                app.open(dir.join("fixture.png"));
                if dir.join("full.flag").exists() {
                    app.active = 0;
                }
                if dir.join("second.png").exists() {
                    app.open(dir.join("second.png"));
                }
                if dir.join("compare.flag").exists() {
                    if let Ok(raw) = std::fs::read(dir.join("bounds.json")) {
                        let edits: Vec<(usize, Bounds)> = serde_json::from_slice(&raw).unwrap();
                        for (i, b) in edits {
                            app.recrop(i, b).unwrap();
                        }
                    }
                    app.common = std::fs::read_to_string(dir.join("calibration.txt")).unwrap();
                    app.assign_length().unwrap();
                    for (i, v) in app.views.iter_mut().enumerate() {
                        if v.included {
                            if !dir.join("separate.flag").exists() {
                                v.group = format!("测试分组 {}", 1 + i.saturating_sub(1) / 2);
                            }
                            app.queue.push_back(i);
                        }
                    }
                    app.compare = true;
                    app.comparison_test = Some(dir);
                } else {
                    app.views[app.active].smoke = Some(dir);
                }
            } else if let Some(p) = path {
                app.open(p)
            }
            Ok(Box::new(app))
        }),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn panel_calibration_is_local_and_changing_modes_invalidates_roi() {
        let make = |index| {
            let mut f = Frame {
                w: 240,
                h: 220,
                bits: 8,
                gray: vec![80; 240 * 220],
                rgb: vec![80; 240 * 220 * 3],
            };
            for y in 150..167 {
                f.gray[y * 240 + 60..y * 240 + 160].fill(250);
            }
            Lab::view(PathBuf::new(), f, [0, 220, 0, 240], index, true)
        };
        let mut ws = Workspace {
            views: vec![Lab::empty(), make(1), make(2)],
            active: 1,
            ..Default::default()
        };
        ws.views[1].apply_bar(20.).unwrap();
        ws.views[1].analyze().unwrap();
        ws.active = 2;
        assert_eq!(ws.views[ws.active].calibration(), Ok(None));
        ws.views[2].apply_bar(10.).unwrap();
        assert_eq!(ws.views[1].calibration(), Ok(Some(0.2)));
        ws.views[1].legacy = true;
        ws.views[1].clear_auto();
        assert!(ws.views[1].result.is_none());
        assert_eq!(ws.views[1].calibration(), Ok(None));
        assert_eq!(ws.views[2].calibration(), Ok(Some(0.1)));
    }
}

mod batch;
mod legacy;
mod materials;
mod quality;
mod quantitative;
mod review;
mod session;
mod spatial;
mod studio;
mod worker;
