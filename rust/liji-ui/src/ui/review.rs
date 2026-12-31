use super::*;
use liji_particle::validation::{compare, Scores, Target};
use sha2::{Digest, Sha256};
use std::path::Path;
#[derive(serde::Serialize)]
pub(super) struct Review {
    pub scores: Scores,
    reference_sha256: String,
    excluded_pixels: usize,
    #[serde(skip)]
    overlay: Vec<u8>,
}
impl Lab {
    pub(super) fn validate_png(&mut self, path: &Path) -> Result<(), String> {
        let truth = self.read_reference(path)?;
        self.validate_mask(truth)
    }
    pub(super) fn read_reference(&self, path: &Path) -> Result<Vec<u8>, String> {
        let f = self.frame.as_ref().ok_or("请打开图像")?;

        if !self.picks.is_empty() {
            return Err("请先完成修正".into());
        }
        let reader = image::ImageReader::open(path).map_err(|e| e.to_string())?;
        if reader.format() != Some(image::ImageFormat::Png)
            || reader.into_dimensions().map_err(|e| e.to_string())? != (f.w as u32, f.h as u32)
        {
            return Err(bi_format!(
                "需要当前视野 {} × {} 的 PNG，禁止缩放",
                "Use a {} × {} PNG at original size",
                f.w,
                f.h
            ));
        }
        let image = image::open(path).map_err(|e| e.to_string())?;
        let image::DynamicImage::ImageLuma8(mask) = image else {
            return Err("请提供 8 位单通道灰度 PNG".into());
        };
        if mask.dimensions() != (f.w as u32, f.h as u32) {
            return Err("标注尺寸不符".into());
        }
        let truth = mask.into_raw();
        if truth.iter().any(|&x| x != 0 && x != 255) {
            return Err("标注像素只能为 0 或 255".into());
        }
        Ok(truth)
    }
    pub(super) fn validate_mask(&mut self, mut truth: Vec<u8>) -> Result<(), String> {
        let f = self.frame.as_ref().ok_or("无图像")?;
        let a = self.grains.as_ref().ok_or("请先识别颗粒")?;
        let reference_sha256 = format!("{:x}", Sha256::digest(&truth));
        let kind = match self.review_kind {
            1 => Target::Contour,
            2 => Target::Interface,
            _ => Target::Foreground,
        };
        let mut pred = a.mask(kind);
        let mut excluded_pixels = 0;
        if let Some(bar) = self.bar.filter(|_| self.grain_mask) {
            for (i, m) in bar.mask(f, self.legacy).into_iter().enumerate() {
                if m != 0 {
                    pred[i] = 0;
                    truth[i] = 0;
                    excluded_pixels += 1;
                }
            }
        }
        let scores = compare(
            &pred,
            &truth,
            f.w,
            kind,
            if self.review_kind == 0 {
                0
            } else {
                self.tolerance
            },
        )?;
        let mut overlay = f.rgb.clone();
        for ((px, &x), &y) in overlay
            .as_chunks_mut::<3>()
            .0
            .iter_mut()
            .zip(&pred)
            .zip(&truth)
        {
            *px = match (x > 0, y > 0) {
                (true, true) => [26, 185, 153],
                (true, false) => [250, 122, 56],
                (false, true) => [93, 158, 255],
                _ => px.map(|v| v / 3),
            };
        }
        self.review = Some(Review {
            scores,
            reference_sha256,
            excluded_pixels,
            overlay,
        });
        self.show_errors = true;
        self.original = false;
        self.texture = None;
        Ok(())
    }
    pub(super) fn error_overlay(&self) -> Option<&Vec<u8>> {
        self.review
            .as_ref()
            .filter(|_| self.show_errors)
            .map(|r| &r.overlay)
    }
    pub(super) fn review_controls(&mut self, ui: &mut egui::Ui) {
        egui::Frame::new()
            .fill(tint())
            .corner_radius(8)
            .inner_margin(10)
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                if ui
                    .add_enabled(
                        self.picks.is_empty(),
                        egui::Button::new(
                            RichText::new(t("标注编辑器   /   算法对比   /   质量评价"))
                                .color(Color32::WHITE),
                        )
                        .fill(TEAL),
                    )
                    .clicked()
                {
                    self.studio.open = true;
                    self.studio.pair = None;
                }
                ui.label(RichText::new(t("人工标注验证")).strong().color(ink()));
                let prev = (self.review_kind, self.tolerance);
                ui.horizontal(|ui| {
                    for (i, label) in [t("前景"), t("全轮廓"), t("接触界")].iter().enumerate()
                    {
                        ui.selectable_value(&mut self.review_kind, i, *label);
                    }
                });
                if self.review_kind > 0 {
                    ui.add(egui::Slider::new(&mut self.tolerance, 0..=5).text(t("容差 px")));
                }
                if prev != (self.review_kind, self.tolerance) {
                    self.clear_review()
                }
                ui.small(t("同尺寸灰度 PNG · 白色 255 为标注，黑色 0 为背景。"));
                if ui.button(t("导入独立标注并核对")).clicked() {
                    if let Some(p) = rfd::FileDialog::new()
                        .add_filter("PNG", &["png"])
                        .pick_file()
                    {
                        self.clear_review();
                        self.note = match self.validate_png(&p) {
                            Ok(()) => t("精确差异图 · 绿为重合，橙为多检，蓝为漏检").into(),
                            Err(e) => e,
                        };
                    }
                }
                if let Some(review) = &self.review {
                    let s = &review.scores;
                    if review.excluded_pixels > 0 {
                        ui.small(bi_format!(
                            "同步排除标注区 {} px",
                            "Excluded {} px",
                            review.excluded_pixels
                        ));
                    }
                    let show = |v: Option<f64>| v.map_or_else(|| "—".into(), |x| format!("{x:.4}"));
                    ui.label(format!("Dice {}    IoU {}", show(s.dice), show(s.iou)));
                    ui.label(format!(
                        "P {}   R {}   F1 {}",
                        show(s.precision),
                        show(s.recall),
                        show(s.f1)
                    ));
                    ui.small(bi_format!(
                        "精确像素  TP {}   FP {}   FN {}",
                        "Exact  TP {}   FP {}   FN {}",
                        s.tp,
                        s.fp,
                        s.fn_count
                    ));
                    if ui
                        .checkbox(&mut self.show_errors, t("绿重合 · 橙多检 · 蓝漏检"))
                        .changed()
                    {
                        self.texture = None;
                        self.original = false
                    }
                    ui.small(t("验证仅在本次会话保留，请导出论文图表存档。"));
                }
            });
    }
    pub(super) fn clear_review(&mut self) {
        self.selected_particle = None;
        self.local_rows.clear();
        self.studio.pair = None;
        self.review = None;
        self.texture = None;
        self.show_errors = false;
    }
    pub(super) fn export_masks(&self, dir: &Path) -> Result<(), String> {
        let Some(a) = &self.grains else { return Ok(()) };
        let f = self.frame.as_ref().ok_or("无图像")?;
        for (kind, name) in [
            (Target::Foreground, "foreground"),
            (Target::Contour, "contours"),
            (Target::Interface, "interfaces"),
        ] {
            image::save_buffer(
                dir.join(format!("{name}.png")),
                &a.mask(kind),
                f.w as u32,
                f.h as u32,
                image::ColorType::L8,
            )
            .map_err(|e| e.to_string())?;
        }
        if let Some(r) = &self.review {
            image::save_buffer(
                dir.join("validation.png"),
                &r.overlay,
                f.w as u32,
                f.h as u32,
                image::ColorType::Rgb8,
            )
            .map_err(|e| e.to_string())?;
            std::fs::write(
                dir.join("validation.json"),
                serde_json::to_vec_pretty(r).map_err(|e| e.to_string())?,
            )
            .map_err(|e| e.to_string())?;
        }
        Ok(())
    }
}
