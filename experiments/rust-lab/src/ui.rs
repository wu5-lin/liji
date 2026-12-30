use crate::{
    geometry::{Point, Query, Reading},
    roi::{self, Frame, Region, ResultMap},
};
use eframe::egui::{self, Color32, Pos2, RichText, Stroke, TextureHandle, Vec2};
use std::path::PathBuf;
const TEAL: Color32 = Color32::from_rgb(0, 117, 107);
const INK: Color32 = Color32::from_rgb(23, 48, 66);
const GOLD: Color32 = Color32::from_rgb(255, 199, 73);
const TOOLS: [(&str, &str, usize); 7] = [
    ("矩形", "rect", 2),
    ("多边形", "polygon", 0),
    ("排除框", "exclude", 2),
    ("长度", "length", 2),
    ("夹角", "angle", 3),
    ("面积", "area", 0),
    ("测宽", "width", 2),
];
#[derive(Default)]
struct Lab {
    file: Option<PathBuf>,
    frame: Option<Frame>,
    texture: Option<TextureHandle>,
    region: Region,
    result: Option<ResultMap>,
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
    fn open(&mut self, path: PathBuf) {
        match Frame::load(&path) {
            Ok(frame) => {
                *self = Self {
                    file: Some(path),
                    frame: Some(frame),
                    smoke: self.smoke.take(),
                    ..Self::empty()
                };
                self.note = "请核对比例尺。留空时使用像素单位。".into();
            }
            Err(e) => self.note = format!("打开失败  ·  {e}"),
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
        self.result = None;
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
        self.result = Some(roi::analyze(frame, &self.region, None)?);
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
                count: self.count,
                spacing: self.spacing as f64,
            };
            let reading = q.read(
                self.frame.as_ref().ok_or("请打开图像")?,
                self.calibration()?,
            )?;
            self.records.push((q, reading, self.calibration()?));
            self.note = "测量已记录".into();
        }
        self.pending.clear();
        Ok(())
    }
    fn export(&self) -> Result<(), String> {
        let frame = self.frame.as_ref().ok_or("请先打开图像")?;
        if !self.pending.is_empty() {
            return Err("请先完成取点".into());
        }
        if self.result.is_none() && self.records.is_empty() {
            return Err("没有可导出的结果".into());
        }
        let scale = self.calibration()?;
        let mut measurements = vec![];
        for (q, _, _) in &self.records {
            measurements.push(serde_json::json!({"query":q,"reading":q.read(frame,scale)?}));
        }
        let doc = serde_json::json!({"lab":"0.1.0","image":self.file.as_ref().and_then(|x|x.file_name()).map(|x|x.to_string_lossy()),
 "width":frame.w,"height":frame.h,"bits":frame.bits,"um_per_px":scale,
 "region":self.result.as_ref().map(|_|&self.region),"roi":self.result.as_ref().map(|r|&r.stats),
 "geometry":measurements});
        if let Some(path) = rfd::FileDialog::new()
            .set_file_name("measurement.json")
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
                .map_err(|e| format!("请指定新文件  ·  {e}"))?;
        }
        Ok(())
    }
    fn controls(&mut self, ui: &mut egui::Ui) {
        ui.spacing_mut().item_spacing = Vec2::new(7., 9.);
        ui.heading("比例尺标定");
        ui.horizontal(|ui| {
            if ui
                .add(
                    egui::TextEdit::singleline(&mut self.scale)
                        .hint_text("留空使用像素")
                        .desired_width(143.),
                )
                .changed()
            {
                self.invalidate();
            }
            ui.label("µm / px");
        });
        ui.separator();
        for (title, range) in [("局部分析", 0..3), ("几何测量", 3..7)] {
            ui.heading(title);
            ui.horizontal_wrapped(|ui| {
                for k in range {
                    if ui.selectable_label(self.tool == k, TOOLS[k].0).clicked() {
                        self.pending.clear();
                        self.tool = k;
                    }
                }
            });
        }
        if self.tool == 6 {
            ui.horizontal(|ui| {
                ui.label("截线数");
                egui::ComboBox::from_id_salt("count")
                    .selected_text(self.count.to_string())
                    .show_ui(ui, |ui| {
                        for n in [1, 3, 5, 7, 9] {
                            ui.selectable_value(&mut self.count, n, n.to_string());
                        }
                    });
                ui.label("间距");
                ui.add(
                    egui::DragValue::new(&mut self.spacing)
                        .range(1..=999)
                        .suffix(" px"),
                );
            });
        }
        ui.label(match self.tool {
            0 | 2 => "点选两个对角。重画选区会清空排除框。",
            1 | 5 => "按顺序取点，再点闭合或按 Enter。",
            4 => "依次选三点，第二点为角的顶点。",
            6 => "垂直跨过单条亮带或暗带，两端留背景。",
            _ => "点选线段的两个端点。",
        });
        ui.horizontal(|ui| {
            if ui.button("撤销").clicked() {
                self.undo()
            }
            if ui
                .add_enabled(TOOLS[self.tool].2 == 0, egui::Button::new("闭合"))
                .clicked()
            {
                self.complete()
            }
            if ui.button("全图").clicked() {
                self.region.points.clear();
                self.region.exclusions.clear();
                self.pending.clear();
                self.invalidate()
            }
        });
        ui.separator();
        ui.horizontal(|ui| {
            if ui.checkbox(&mut self.auto, "自动阈值").changed() {
                if !self.auto {
                    if let Some(r) = &self.result {
                        self.level = r.stats.threshold.to_string()
                    }
                }
                self.invalidate()
            }
            if ui.checkbox(&mut self.region.dark, "暗色目标").changed() {
                self.invalidate()
            }
        });
        if !self.auto
            && ui
                .add(egui::TextEdit::singleline(&mut self.level).hint_text("手动阈值"))
                .changed()
        {
            self.invalidate()
        }
        if ui
            .add_sized(
                [ui.available_width(), 34.],
                egui::Button::new(RichText::new("分析选区").color(Color32::WHITE)).fill(TEAL),
            )
            .clicked()
        {
            if let Err(e) = self.analyze() {
                self.note = e.into()
            }
        }
        if let Some(r) = &self.result {
            let s = &r.stats;
            ui.label(
                RichText::new(format!("{:.6} %", s.percent))
                    .color(TEAL)
                    .size(23.),
            );
            ui.label(format!(
                "目标 {} / 有效 {} px\n阈值 {}   ·   完整连通域 {}",
                s.target,
                s.valid,
                s.threshold,
                s.diameters.len()
            ));
            if let Some(a) = s.area {
                ui.label(format!("目标面积 {a:.8} µm²"));
            }
            if ui.checkbox(&mut self.original, "查看原图").changed() {
                self.texture = None;
            }
        }
        if !self.records.is_empty() {
            ui.separator();
            ui.heading("测量记录");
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
                            ui.label("比例尺超出范围");
                            continue;
                        };
                        *r = v;
                        *previous = scale;
                    }
                    {
                        let label = TOOLS.iter().find(|x| x.1 == q.kind).unwrap().0;
                        ui.label(format!("{}  {}   {:.8} {}", i + 1, label, r.value, unit));
                        if !r.sections.is_empty() {
                            ui.small(format!(
                                "有效截线  {}/{}",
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
            self.note = format!("请检查取点  ·  {e}");
            self.pending.pop();
        }
    }
    fn undo(&mut self) {
        if self.pending.pop().is_some() {
            return;
        }
        if self.tool >= 3 {
            self.records.pop();
        } else {
            if self.region.exclusions.pop().is_none() {
                self.region.points.clear()
            }
            self.invalidate();
        }
    }
    fn canvas(&mut self, ui: &mut egui::Ui) {
        let Some(f) = &self.frame else {
            ui.vertical_centered(|ui| {
                ui.add_space(ui.available_height() * 0.34);
                ui.heading("打开图像或拖到这里");
                ui.label("本地分析   /   8 位图像与 16 位灰度图");
            });
            return;
        };
        if self.texture.is_none() {
            let rgb = self
                .result
                .as_ref()
                .filter(|_| !self.original)
                .map_or(&f.rgb, |r| &r.overlay);
            let limit = ui.ctx().input(|i| i.max_texture_side).min(8192);
            let step = f.w.max(f.h).div_ceil(limit).max(1);
            let img = if step == 1 {
                egui::ColorImage::from_rgb([f.w, f.h], rgb)
            } else {
                let mut buf = vec![];
                for row in rgb.chunks_exact(f.w * 3).step_by(step) {
                    for p in row.chunks_exact(3).step_by(step) {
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
        let draw = size * fit * self.zoom;
        let mut clicked = None;
        egui::ScrollArea::both().show(ui, |ui| {
            let (rect, response) = ui.allocate_exact_size(draw, egui::Sense::click());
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
            trace(&self.region.points, true, GOLD);
            for p in &self.region.exclusions {
                trace(p, true, Color32::LIGHT_RED)
            }
            for (q, r, _) in &self.records {
                for pair in r.sections.iter().flatten() {
                    trace(pair, false, GOLD)
                }
                trace(&q.points, q.kind == "area", Color32::LIGHT_GREEN)
            }
            trace(&self.pending, false, Color32::WHITE);
            if response.clicked() {
                if let Some(pt) = response.interact_pointer_pos() {
                    let frac = (pt - rect.min) / draw;
                    clicked = Some([frac.x as f64 * f.w as f64, frac.y as f64 * f.h as f64]);
                }
            }
        });
        if let Some(pt) = clicked {
            self.pending.push(pt);
            if self.pending.len() == TOOLS[self.tool].2 {
                self.complete()
            }
        }
    }
}
impl eframe::App for Lab {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        if let Some(path) = ctx.input(|i| i.raw.dropped_files.first().and_then(|f| f.path.clone()))
        {
            self.open(path)
        }
        if !ctx.wants_keyboard_input() {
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
        egui::TopBottomPanel::top("nav")
            .frame(egui::Frame::new().inner_margin(15).fill(Color32::WHITE))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new("Liji  /  Rust Lab")
                            .color(INK)
                            .strong()
                            .size(21.),
                    );
                    ui.colored_label(TEAL, "0.1.0  实验版");
                    ui.separator();
                    if ui.button("打开图像").clicked() {
                        if let Some(p) = rfd::FileDialog::new()
                            .add_filter("Image", &["png", "tif", "tiff", "bmp", "jpg", "jpeg"])
                            .pick_file()
                        {
                            self.open(p)
                        }
                    }
                    if ui.button("导出 JSON").clicked() {
                        if let Err(e) = self.export() {
                            self.note = e
                        }
                    }
                    if ui.button("适应").clicked() {
                        self.zoom = 1.
                    }
                    ui.add(
                        egui::Slider::new(&mut self.zoom, 1.0..=16.0)
                            .logarithmic(true)
                            .suffix("×"),
                    );
                });
            });
        egui::TopBottomPanel::bottom("status").show(ctx, |ui| {
            ui.horizontal(|ui| {
                if let Some(f) = &self.frame {
                    ui.label(format!("{} × {}   {} bit", f.w, f.h, f.bits));
                    ui.separator();
                }
                ui.label(&self.note);
            });
        });
        egui::SidePanel::right("measure")
            .exact_width(300.)
            .frame(egui::Frame::new().inner_margin(16).fill(Color32::WHITE))
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    ui.add_enabled_ui(self.frame.is_some(), |ui| self.controls(ui));
                });
            });
        egui::CentralPanel::default().show(ctx, |ui| self.canvas(ui));
        if let Some(dir) = &self.smoke {
            let dir = dir.clone();
            self.ticks += 1;
            if self.ticks == 2 {
                self.analyze().unwrap();
            }
            if self.ticks == 5 {
                let s = &self.result.as_ref().unwrap().stats;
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
    let smoke = path
        .as_ref()
        .is_some_and(|p| p.as_os_str() == "--ui-test")
        .then(|| PathBuf::from(std::env::args_os().nth(2).unwrap()));
    let opts = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1110., 735.])
            .with_min_inner_size([790., 515.]),
        ..Default::default()
    };
    eframe::run_native(
        "Liji Rust Lab",
        opts,
        Box::new(move |cc| {
            let ctx = &cc.egui_ctx;
            let mut fonts = egui::FontDefinitions::default();
            if let Ok(buf) = std::fs::read(
                PathBuf::from(std::env::var_os("WINDIR").unwrap_or_default())
                    .join("Fonts/msyh.ttc"),
            ) {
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
            ctx.set_visuals(egui::Visuals::light());
            ctx.style_mut(|style| {
                style.spacing.button_padding = Vec2::new(10., 7.);
                style.visuals.selection.bg_fill = TEAL;
                style.visuals.selection.stroke.color = Color32::WHITE;
                style.visuals.panel_fill = Color32::from_rgb(235, 242, 245);
                for font in style.text_styles.values_mut() {
                    font.size += 2.;
                }
            });
            let mut app = Lab::empty();
            if let Some(dir) = smoke {
                app.open(dir.join("fixture.png"));
                app.smoke = Some(dir)
            } else if let Some(p) = path {
                app.open(p)
            }
            Ok(Box::new(app))
        }),
    )
}
