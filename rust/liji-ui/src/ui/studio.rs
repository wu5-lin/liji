use super::*;
use liji_particle::validation::{compare, Scores, Target};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::path::Path;
const NAMES: [&str; 3] = ["前景", "全轮廓", "接触界"];
const METHODS: [&str; 2] = ["A   标准分水岭", "B   晶界增强"];
#[derive(Default)]
pub(super) struct Studio {
    pub open: bool,
    focus: Vec2,
    pub pair: Option<[Candidate; 2]>,
    layers: [Layer; 3],
    erase: bool,
    radius: usize,
    drawing: Option<TextureHandle>,
}
impl Studio {
    pub(super) fn pack(&self) -> Option<[Vec<u8>; 3]> {
        self.layers.iter().any(|l| !l.mask.is_empty()).then(|| {
            self.layers.each_ref().map(|l| {
                l.mask
                    .chunks(8)
                    .map(|bits| {
                        bits.iter()
                            .enumerate()
                            .fold(0u8, |b, (i, &p)| b | (u8::from(p != 0) << i))
                    })
                    .collect()
            })
        })
    }
    pub(super) fn unpack(&mut self, data: Option<[Vec<u8>; 3]>, n: usize) -> Result<(), String> {
        if let Some(data) = data {
            for (l, bytes) in self.layers.iter_mut().zip(data) {
                if bytes.is_empty() {
                    continue;
                }
                if bytes.len() != n.div_ceil(8) {
                    return Err("标注与视野尺寸不符".into());
                }
                l.mask = (0..n)
                    .map(|i| 255 * ((bytes[i / 8] >> (i % 8)) & 1))
                    .collect();
            }
        }
        Ok(())
    }
}
type Delta = Vec<(usize, u8)>;
#[derive(Default)]
struct Layer {
    mask: Vec<u8>,
    undo: Vec<Delta>,
    redo: Vec<Delta>,
    stroke: Delta,
    last: Option<(usize, usize)>,
    confirmed: bool,
}
impl Layer {
    fn paint(&mut self, w: usize, h: usize, to: (usize, usize), radius: usize, value: u8) {
        self.mask.resize(w * h, 0);
        let (x, y) = self.last.unwrap_or(to);
        let n = x.abs_diff(to.0).max(y.abs_diff(to.1)).max(1);
        for i in 0..=n {
            let a = (x * (n - i) + to.0 * i + n / 2) / n;
            let b = (y * (n - i) + to.1 * i + n / 2) / n;
            for r in b.saturating_sub(radius)..=(b + radius).min(h - 1) {
                for c in a.saturating_sub(radius)..=(a + radius).min(w - 1) {
                    let j = r * w + c;
                    if r.abs_diff(b).pow(2) + c.abs_diff(a).pow(2) <= radius * radius
                        && self.mask[j] != value
                    {
                        self.stroke.push((j, self.mask[j]));
                        self.mask[j] = value;
                    }
                }
            }
        }
        self.last = Some(to);
        self.confirmed = false;
    }
    fn finish(&mut self) {
        self.last = None;
        if self.stroke.is_empty() {
            return;
        }
        self.undo.push(std::mem::take(&mut self.stroke));
        self.redo.clear();
        while self.undo.len() > 1
            && (self.undo.len() > 100 || self.undo.iter().map(Vec::len).sum::<usize>() > 2_000_000)
        {
            self.undo.remove(0);
        }
    }
    fn history(&mut self, redo: bool) {
        self.finish();
        let (src, dst) = if redo {
            (&mut self.redo, &mut self.undo)
        } else {
            (&mut self.undo, &mut self.redo)
        };
        if let Some(mut delta) = src.pop() {
            for (j, v) in delta.iter_mut().rev() {
                std::mem::swap(v, &mut self.mask[*j]);
            }
            delta.reverse();
            dst.push(delta);
            self.confirmed = false;
        }
    }
}
pub(super) struct Candidate {
    a: Analysis,
    tex: Option<TextureHandle>,
    score: Option<Scores>,
}
fn texture(ui: &egui::Ui, f: &Frame, rgb: &[u8]) -> TextureHandle {
    let step =
        f.w.max(f.h)
            .div_ceil(ui.ctx().input(|i| i.max_texture_side).min(8192))
            .max(1);
    let pixels = rgb
        .chunks_exact(f.w * 3)
        .step_by(step)
        .flat_map(|row| {
            row.as_chunks::<3>()
                .0
                .iter()
                .step_by(step)
                .map(|v| Color32::from_rgb(v[0], v[1], v[2]))
        })
        .collect();
    ui.ctx().load_texture(
        "studio",
        egui::ColorImage {
            size: [f.w.div_ceil(step), f.h.div_ceil(step)],
            pixels,
        },
        egui::TextureOptions::NEAREST,
    )
}
fn summary(a: &Analysis) -> serde_json::Value {
    let r = &a.report;
    json!({"settings":r.settings,"threshold":r.threshold,"n":r.particles.len(),"total":r.total,"border_kept":r.particles.iter().filter(|p|p.touches_border).count(),"mean_um":r.mean_um,"d10_d50_d90_um":r.d10_d50_d90_um,"scale":r.scale})
}
fn fmt(v: Option<f64>) -> String {
    v.map_or("—".into(), |x| format!("{x:.4}"))
}
impl Lab {
    pub(super) fn smoke_studio(&mut self, dir: &Path) -> Result<(), String> {
        self.studio.open = true;
        if dir.join("reference.png").exists() {
            let mask = self.read_reference(&dir.join("reference.png"))?;
            self.studio.layers[0].mask = mask;
            self.studio.layers[0].confirmed = true;
        }
        if !dir.join("editor.flag").exists() {
            self.compare_pair()?;
            let out = dir.join("comparison");
            std::fs::create_dir(&out).map_err(|e| e.to_string())?;
            self.save_quality(&out)?;
        }
        Ok(())
    }
    pub(super) fn compare_pair(&mut self) -> Result<(), String> {
        self.studio.pair = None;
        let f = self.frame.as_ref().ok_or("无图像")?;
        let scale = self.calibration()?.ok_or("请先标定")?;
        let blocked = if self.grain_mask {
            Some(self.bar.ok_or("未识别标尺")?.mask(f, self.legacy))
        } else {
            None
        };
        let layer = &self.studio.layers[self.review_kind];
        let kind = [Target::Foreground, Target::Contour, Target::Interface][self.review_kind];
        let run = |geodesic| -> Result<Candidate, String> {
            let a = particles::analyze(
                f,
                blocked.as_deref(),
                scale,
                Settings {
                    split: true,
                    geodesic,
                    ..self.settings
                },
            )?;
            let score = if layer.confirmed {
                let mut pred = a.mask(kind);
                let mut truth = layer.mask.clone();
                if let Some(b) = &blocked {
                    for (i, &v) in b.iter().enumerate() {
                        if v != 0 {
                            truth[i] = 0;
                            pred[i] = 0;
                        }
                    }
                }
                Some(compare(
                    &pred,
                    &truth,
                    f.w,
                    kind,
                    if self.review_kind == 0 {
                        0
                    } else {
                        self.tolerance
                    },
                )?)
            } else {
                None
            };
            Ok(Candidate {
                a,
                tex: None,
                score,
            })
        };
        self.studio.focus = Vec2::splat(0.5);
        self.studio.pair = Some([run(false)?, run(true)?]);
        Ok(())
    }
    pub(super) fn save_quality(&self, dir: &Path) -> Result<(), String> {
        let f = self.frame.as_ref().ok_or("无图像")?;
        let pair = self.studio.pair.as_ref().ok_or("请先对比")?;
        let layer = &self.studio.layers[self.review_kind];
        let mut rows = vec![];
        for (i, c) in pair.iter().enumerate() {
            image::save_buffer(
                dir.join(["standard.png", "enhanced.png"][i]),
                &c.a.overlay,
                f.w as u32,
                f.h as u32,
                image::ColorType::Rgb8,
            )
            .map_err(|e| e.to_string())?;
            rows.push(json!({"analysis":summary(&c.a),"validation":c.score}));
        }
        if layer.confirmed {
            self.save_layer(&dir.join("reference.png"))?;
        }
        let report = json!({"version":env!("CARGO_PKG_VERSION"),"size":[f.w,f.h],"rgb_sha256":format!("{:x}",Sha256::digest(&f.rgb)),"panel":self.index,"mask_annotations":self.grain_mask,"legacy":self.legacy,"applied_bar_um":self.applied,"current":self.grains.as_ref().map(summary),"manual_edits":self.changes.len(),"current_validation":self.review,"reference_confirmed":layer.confirmed,"reference_kind":NAMES[self.review_kind],"algorithms":rows,"count_delta_b_minus_a":pair[1].a.report.particles.len() as i64-pair[0].a.report.particles.len() as i64});
        std::fs::write(
            dir.join("quality.json"),
            serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
        )
        .map_err(|e| e.to_string())
    }
    fn save_layer(&self, path: &Path) -> Result<(), String> {
        let f = self.frame.as_ref().ok_or("无图像")?;
        image::save_buffer_with_format(
            path,
            &self.studio.layers[self.review_kind].mask,
            f.w as u32,
            f.h as u32,
            image::ColorType::L8,
            image::ImageFormat::Png,
        )
        .map_err(|e| e.to_string())
    }
    fn invalidate_layer(&mut self) {
        self.clear_review();
        self.studio.drawing = None;
    }
    fn studio_controls(&mut self, ui: &mut egui::Ui) {
        ui.heading("标注与质量核查");
        ui.small(self.title());
        ui.add_space(8.);
        ui.horizontal(|ui| {
            if ui.button("返回测量").clicked() {
                self.studio.open = false;
                self.studio.pair = None;
                self.studio.drawing = None;
            }
            if ui.button("编辑标注").clicked() {
                self.studio.pair = None;
            }
        });
        ui.separator();
        let prev = self.review_kind;
        ui.horizontal(|ui| {
            for (i, n) in NAMES.iter().enumerate() {
                ui.selectable_value(&mut self.review_kind, i, *n);
            }
        });
        if self.review_kind != prev {
            self.invalidate_layer();
        }
        let k = self.review_kind;
        if k != 0
            && ui
                .add(egui::Slider::new(&mut self.tolerance, 0..=5).text("容差 px"))
                .changed()
        {
            self.invalidate_layer();
        }
        if self.studio.pair.is_none() {
            ui.horizontal(|ui| {
                ui.selectable_value(&mut self.studio.erase, false, "画笔");
                ui.selectable_value(&mut self.studio.erase, true, "橡皮");
                if ui.button("撤销").clicked() {
                    self.studio.layers[k].history(false);
                    self.invalidate_layer();
                }
                if ui.button("重做").clicked() {
                    self.studio.layers[k].history(true);
                    self.invalidate_layer();
                }
            });
            ui.add(egui::Slider::new(&mut self.studio.radius, 0..=32).text("半径 px"));
            ui.small("在原图上拖动。半径 0 为单像素。标注随项目保存，也可另存 PNG。");
            ui.horizontal(|ui| {
                if ui
                    .button("打开 PNG")
                    .on_hover_text("替换当前图层，可撤销")
                    .clicked()
                {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter("PNG", &["png"])
                        .pick_file()
                    {
                        match self.read_reference(&p) {
                            Ok(mask) => {
                                let l = &mut self.studio.layers[k];
                                l.mask.resize(mask.len(), 0);
                                l.stroke = l
                                    .mask
                                    .iter()
                                    .zip(&mask)
                                    .enumerate()
                                    .filter_map(|(i, (&a, &b))| (a != b).then_some((i, a)))
                                    .collect();
                                l.mask = mask;
                                l.finish();
                                l.confirmed = false;
                                self.invalidate_layer();
                                self.note = "已导入，请核对目标类型及视野".into();
                            }
                            Err(e) => self.note = e,
                        }
                    }
                }
                if ui
                    .add_enabled(
                        !self.studio.layers[k].mask.is_empty(),
                        egui::Button::new("另存 PNG"),
                    )
                    .clicked()
                {
                    if let Some(p) = rfd::FileDialog::new()
                        .set_file_name(format!("{}.png", NAMES[k]))
                        .save_file()
                    {
                        self.note = self.save_layer(&p).err().unwrap_or("标注已保存".into());
                    }
                }
            });
            if !self.studio.layers[k].mask.is_empty() {
                if ui
                    .checkbox(
                        &mut self.studio.layers[k].confirmed,
                        "已核对整幅有效区，未画区域均为阴性",
                    )
                    .changed()
                {
                    self.clear_review();
                }
                if self.studio.layers[k].confirmed
                    && ui.button("验证当前结果并查看误差图").clicked()
                {
                    match self.validate_mask(self.studio.layers[k].mask.clone()) {
                        Ok(()) => {
                            self.studio.open = false;
                            self.studio.drawing = None;
                            self.note = "绿重合 · 橙多检 · 蓝漏检".into();
                        }
                        Err(e) => self.note = e,
                    }
                }
            }
        }
        ui.separator();
        if ui
            .add_sized(
                [ui.available_width(), 33.],
                egui::Button::new(RichText::new("同参数对比  A / B").color(Color32::WHITE))
                    .fill(TEAL),
            )
            .clicked()
        {
            self.note = self
                .compare_pair()
                .err()
                .unwrap_or("仅改变分离算法 · 两组均不含手动修正".into());
        }
        ui.small("核查标定、边缘截断与算法敏感性。差异仅提示需复核的结果。");
        if let Some(a) = &self.grains {
            ui.label(format!(
                "标定 {:.6} µm/px   ·   修正 {} 次",
                a.report.scale,
                self.changes.len()
            ));
        }
        if !self.studio.layers[k].confirmed {
            ui.colored_label(
                Color32::from_rgb(155, 78, 12),
                "缺少已确认的完整标注，准确性未验证",
            );
        }
        if let Some(pair) = &self.studio.pair {
            let [a, b] = pair.each_ref().map(|c| &c.a.report);
            ui.label(
                RichText::new(format!(
                    "B − A    数量 {:+}    D50 {} µm",
                    b.particles.len() as i64 - a.particles.len() as i64,
                    fmt(b
                        .d10_d50_d90_um
                        .zip(a.d10_d50_d90_um)
                        .map(|(b, a)| b[1] - a[1]))
                ))
                .strong()
                .color(TEAL),
            );
            for (i, c) in pair.iter().enumerate() {
                let r = &c.a.report;
                egui::Frame::new()
                    .fill(Color32::from_rgb(235, 244, 248))
                    .corner_radius(8)
                    .inner_margin(9)
                    .show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new(METHODS[i]).strong().color(INK));
                        ui.label(format!(
                            "保留 {} / {}   ·   触边 {}",
                            r.particles.len(),
                            r.total,
                            r.particles.iter().filter(|p| p.touches_border).count()
                        ));
                        ui.label(format!(
                            "D50 {}   均值 {} µm",
                            fmt(r.d10_d50_d90_um.map(|x| x[1])),
                            fmt(r.mean_um)
                        ));
                        if let Some(s) = &c.score {
                            ui.label(format!(
                                "Dice {}   IoU {}   F1 {}",
                                fmt(s.dice),
                                fmt(s.iou),
                                fmt(s.f1)
                            ));
                            ui.small(format!(
                                "精确率 {}   召回率 {}",
                                fmt(s.precision),
                                fmt(s.recall)
                            ));
                        }
                    });
            }
            if ui.button("导出质量报告与对照图").clicked() {
                if let Some(root) = rfd::FileDialog::new().pick_folder() {
                    self.note = (|| -> Result<(), String> {
                        for i in 1..=9999 {
                            let d = root.join(format!("Liji-quality-{i:03}"));
                            match std::fs::create_dir(&d) {
                                Ok(()) => return self.save_quality(&d),
                                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                                Err(e) => return Err(e.to_string()),
                            }
                        }
                        Err("目录已满".into())
                    })()
                    .err()
                    .unwrap_or("质量报告已导出".into());
                }
            }
        }
        ui.separator();
        ui.label(&self.note);
    }
    pub(super) fn studio_panel(&mut self, ctx: &egui::Context) {
        egui::SidePanel::right("studio_controls")
            .exact_width(337.)
            .frame(egui::Frame::new().inner_margin(14).fill(Color32::WHITE))
            .show(ctx, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| self.studio_controls(ui));
            });
        egui::CentralPanel::default()
            .frame(egui::Frame::new().inner_margin(14).fill(INK))
            .show(ctx, |ui| {
                let Some(f) = &self.frame else { return };
                let size = Vec2::new(f.w as f32, f.h as f32);
                if let Some(pair) = &mut self.studio.pair {
                    let fit = ((ui.available_width() - 16.) / 2. / size.x)
                        .min((ui.available_height() - 44.) / size.y)
                        .max(0.01);
                    let draw = size * fit;
                    let span = Vec2::splat(1. / self.zoom.max(1.));
                    let uv = egui::Rect::from_min_size(
                        (self.studio.focus - span * 0.5)
                            .clamp(Vec2::ZERO, Vec2::splat(1.) - span)
                            .to_pos2(),
                        span,
                    );
                    ui.horizontal(|ui| {
                        for (i, c) in pair.iter_mut().enumerate() {
                            ui.vertical(|ui| {
                                ui.set_width(draw.x);
                                ui.label(
                                    RichText::new(format!(
                                        "{}    ·    N = {}",
                                        METHODS[i],
                                        c.a.report.particles.len()
                                    ))
                                    .color(Color32::WHITE)
                                    .strong(),
                                );
                                let tex = c.tex.get_or_insert_with(|| texture(ui, f, &c.a.overlay));
                                let (rect, response) =
                                    ui.allocate_exact_size(draw, egui::Sense::click());
                                if response.clicked() {
                                    if let Some(pos) = response.interact_pointer_pos() {
                                        self.studio.focus =
                                            uv.min.to_vec2() + (pos - rect.min) / draw * span;
                                    }
                                }
                                ui.painter().image(tex.id(), rect, uv, Color32::WHITE);
                            });
                        }
                    });
                    ui.colored_label(
                        Color32::WHITE,
                        "青色外缘   /   橙色候选接触界    ·    点击定位，顶部同步缩放",
                    );
                    return;
                }
                let layer = &mut self.studio.layers[self.review_kind];
                let tex = self
                    .studio
                    .drawing
                    .get_or_insert_with(|| {
                        let mut rgb = f.rgb.clone();
                        for (px, &v) in rgb.as_chunks_mut::<3>().0.iter_mut().zip(&layer.mask) {
                            if v != 0 {
                                px.copy_from_slice(&[0, 231, 192]);
                            }
                        }
                        texture(ui, f, &rgb)
                    })
                    .id();
                let fit = (ui.available_width() / size.x).min(ui.available_height() / size.y);
                let draw = size * fit * self.zoom;
                let mut changed = false;
                let margin = ((ui.available_width() - draw.x) / 2.).max(0.);
                egui::ScrollArea::both().show(ui, |ui| {
                    let (stage, _) = ui.allocate_exact_size(
                        draw + Vec2::new(margin * 2., 0.),
                        egui::Sense::hover(),
                    );
                    let rect = egui::Rect::from_center_size(stage.center(), draw);
                    let res = ui.interact(rect, ui.id().with("ink"), egui::Sense::click_and_drag());
                    ui.painter().image(
                        tex,
                        rect,
                        egui::Rect::from_min_max(Pos2::ZERO, Pos2::new(1., 1.)),
                        Color32::WHITE,
                    );
                    let pixel = |p: Pos2| {
                        let t = (p - rect.min) / draw;
                        (
                            ((t.x * size.x) as usize).min(f.w - 1),
                            ((t.y * size.y) as usize).min(f.h - 1),
                        )
                    };
                    let radius = self.studio.radius;
                    if let Some(p) = res.hover_pos() {
                        ui.painter().circle_stroke(
                            p,
                            (radius as f32 + 0.5) * draw.x / size.x,
                            Stroke::new(1.0_f32, GOLD),
                        );
                    }
                    if res.clicked() || res.dragged() || res.drag_stopped() {
                        let v = if self.studio.erase { 0 } else { 255 };
                        if res.drag_started() {
                            if let Some(p) = ui
                                .input(|i| i.pointer.press_origin())
                                .filter(|p| rect.contains(*p))
                            {
                                layer.paint(f.w, f.h, pixel(p), radius, v);
                            }
                        }
                        if let Some(p) = res.interact_pointer_pos().filter(|p| rect.contains(*p)) {
                            layer.paint(f.w, f.h, pixel(p), radius, v);
                            changed = true;
                        } else {
                            layer.last = None;
                        }
                    }
                });
                if !ctx.input(|i| i.pointer.primary_down()) {
                    layer.finish();
                }
                if changed {
                    self.invalidate_layer();
                    ctx.request_repaint();
                }
            });
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bit_layers_roundtrip() {
        let mut s = Studio::default();
        assert!(s.pack().is_none());
        s.layers[2].paint(11, 3, (10, 2), 1, 255);
        let mut t = Studio::default();
        assert!(t.unpack(s.pack(), 32).is_err());
        t.unpack(s.pack(), 33).unwrap();
        assert_eq!(s.layers[2].mask, t.layers[2].mask);
        assert!(t.layers[1].mask.is_empty());
    }
    #[test]
    fn continuous_and_reversible() {
        let mut l = Layer::default();
        l.paint(10, 10, (0, 0), 0, 255);
        l.paint(10, 10, (9, 9), 0, 255);
        l.finish();
        assert_eq!(l.mask.iter().filter(|&&v| v == 255).count(), 10);
        let original = l.mask.clone();
        l.confirmed = true;
        l.paint(10, 10, (0, 0), 2, 0);
        l.finish();
        assert!(!l.confirmed);
        let erased = l.mask.clone();
        assert_eq!(erased[11], 0);
        l.history(false);
        assert_eq!(l.mask, original);
        l.history(true);
        assert_eq!(l.mask, erased);
        l.history(false);
        l.history(false);
        assert_eq!(l.mask, vec![0; 100]);
    }
}
