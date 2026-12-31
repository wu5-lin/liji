use super::*;
use liji_export::Export;
use std::{fs, io, path::Path};

// Compare exact inputs. Group order and every diameter affect the displayed statistics.
pub(super) struct Cached {
    inputs: Vec<(String, Vec<f64>)>,
    result: charts::Summary,
}
impl Cached {
    fn matches(&self, w: &Workspace) -> bool {
        let mut iter = w
            .selected()
            .filter_map(|v| Some((v.group.trim(), &v.grains.as_ref()?.report.particles)));
        for (name, values) in &self.inputs {
            let Some((group, items)) = iter.next() else {
                return false;
            };
            if name != group
                || values.len() != items.len()
                || values
                    .iter()
                    .copied()
                    .ne(items.iter().map(|p| p.diameter_um))
            {
                return false;
            }
        }
        iter.next().is_none()
    }
}
impl Workspace {
    fn selected(&self) -> impl Iterator<Item = &Lab> {
        self.views.iter().filter(|v| v.included)
    }
    fn validate(&self, ready: bool) -> Result<(), String> {
        if self.selected().next().is_none() {
            return Err("请先勾选视野".into());
        }
        for v in self.selected() {
            if v.index == 0 && self.selected().any(|o| o.file == v.file && o.index > 0) {
                return Err("同一文件不能同时纳入整图和子图".into());
            }
            if v.group.trim().is_empty() || v.group.chars().any(char::is_control) {
                return Err("请填写组名".into());
            }
            if v.calibration().ok().flatten().is_none() {
                return Err(bi_format!("{} 尚未标定", "{} needs calibration", v.title()));
            }
            if v.frame.as_ref().is_none_or(|f| !matches!(f.bits, 8 | 16)) {
                return Err(bi_format!(
                    "{} 需要 8 或 16 位图像",
                    "{} needs an 8 or 16 bit image",
                    v.title()
                ));
            }
            if !v.picks.is_empty() {
                return Err(bi_format!(
                    "{} 尚有未完成修正",
                    "{} has unfinished edits",
                    v.title()
                ));
            }
            if ready && v.grains.is_none() {
                return Err(bi_format!(
                    "{} 请先识别颗粒",
                    "{} requires segmentation",
                    v.title()
                ));
            }
        }
        Ok(())
    }
    pub(super) fn assign_length(&mut self) -> Result<(), String> {
        let um = self
            .common
            .trim()
            .parse::<f64>()
            .map_err(|_| "请输入实际标尺长度")?;
        if !(um > 0. && um.is_finite()) {
            return Err("请输入有效的正标尺长度".into());
        }
        let mut n = 0;
        for v in self.views.iter_mut().filter(|v| {
            v.included && v.scale.trim().is_empty() && v.bar.is_some() && v.changes.is_empty()
        }) {
            v.apply_bar(um)?;
            v.length = um.to_string();
            n += 1;
        }
        self.status = bi_format!(
            "已对 {n} 个未标定视野逐图换算，原有标定保持不变",
            "Calibrated {n} fields. Existing scales preserved."
        );
        Ok(())
    }
    fn summary_inputs(&self) -> impl Iterator<Item = (String, Vec<f64>)> + '_ {
        self.selected().filter_map(|v| {
            Some((
                v.group.trim().to_owned(),
                v.grains
                    .as_ref()?
                    .report
                    .particles
                    .iter()
                    .map(|p| p.diameter_um)
                    .collect(),
            ))
        })
    }
    fn summary(&self) -> charts::Summary {
        charts::pool(self.summary_inputs())
    }
    fn refresh_summary(&mut self) {
        if self.summary_cache.as_ref().is_some_and(|c| c.matches(self)) {
            return;
        }
        let inputs: Vec<_> = self.summary_inputs().collect();
        self.summary_cache = Some(Cached {
            result: charts::pool(inputs.iter().cloned()),
            inputs,
        });
    }
    pub(super) fn export_set(&self, parent: &Path) -> io::Result<PathBuf> {
        self.validate(true).map_err(io::Error::other)?;
        let dir = (1..=9999)
            .map(|i| parent.join(format!("Liji-comparison-{i:03}")))
            .find(|p| !p.exists())
            .ok_or_else(|| io::Error::other("请选择其他目录"))?;
        fs::create_dir(&dir)?;
        let summary = self.summary();
        let mut manifest = vec![];
        let mut quality = String::from(super::quality::HEADER);
        for (i, v) in self.selected().enumerate() {
            quality.push_str(&v.quality_row(i + 1).map_err(io::Error::other)?);
            v.save_npz(&dir.join(format!("field-{:03}.npz", i + 1)))?;
            let name = format!("field-{:03}.csv", i + 1);
            let r = &v.grains.as_ref().unwrap().report;
            r.csv(fs::File::create_new(dir.join(&name))?, v.index)?;
            let gid = summary
                .groups
                .iter()
                .position(|g| g.name == v.group.trim())
                .unwrap()
                + 1;
            manifest.push(serde_json::json!({"csv":name,"group_id":format!("G{gid}"),"group":v.group.trim(),
                "file":v.file.as_ref().and_then(|p|p.file_name()).map(|s|s.to_string_lossy()),
                "bits":v.frame.as_ref().unwrap().bits,"panel":v.index,"bounds":v.bounds,"um_per_px":r.scale,"bar_um":v.applied,
                "legacy":v.legacy,"mask_annotations":v.grain_mask,"settings":r.settings,
                "threshold":r.threshold,"edits":v.changes,"count":r.particles.len(),"mean_um":r.mean_um,"quantiles":r.d10_d50_d90_um}));
        }
        summary.save(&dir)?;
        fs::write(dir.join("measurement_quality.csv"), quality)?;
        liji_export::report(&dir, &summary, &manifest, english())?;
        fs::write(
            dir.join("fields.json"),
            serde_json::to_vec_pretty(&serde_json::json!({
            "version":env!("CARGO_PKG_VERSION"),"fields":manifest}))?,
        )?;
        Ok(dir)
    }
    pub(super) fn dashboard(&mut self, ui: &mut egui::Ui, busy: bool) {
        ui.horizontal_wrapped(|ui| {
            ui.heading(
                RichText::new(t("批量分析与样品对比"))
                    .size(24.)
                    .color(ink()),
            );
            ui.add_space(20.);
            let n = self.selected().count();
            let ready = self.selected().filter(|v| v.grains.is_some()).count();
            let count: usize = self
                .selected()
                .filter_map(|v| v.grains.as_ref())
                .map(|a| a.report.particles.len())
                .sum();
            for label in [
                bi_format!("已完成  {ready} / {n}  视野", "Ready  {ready} / {n} fields"),
                bi_format!("入选  {count}  颗粒", "Retained  {count} particles"),
            ] {
                egui::Frame::new()
                    .fill(tint())
                    .corner_radius(6)
                    .inner_margin(7)
                    .show(ui, |ui| {
                        ui.colored_label(accent(), RichText::new(label).strong());
                    });
            }
            if self.status.is_empty() {
                ui.label(t("同名视野按颗粒合并统计。"));
            }
            if busy && ui.button(t("停止剩余任务")).clicked() {
                self.queue.clear();
                self.stopped = true;
                self.status = t("已取消排队，正在完成运行中的视野").into();
            }
            if !self.status.is_empty() {
                ui.colored_label(accent(), t(&self.status));
            }
        });
        if self.views[0].file.is_none() {
            ui.label(t("点击上方“添加图像”或拖入多个文件。"));
            return;
        }
        if busy {
            ui.spinner();
        } else {
            self.batch_body(ui);
        }
    }
    fn batch_body(&mut self, ui: &mut egui::Ui) {
        let width = (ui.ctx().screen_rect().width() - 84.).max(790.);
        let gap = ((width - 750.) / 7.).clamp(12., 64.);
        egui::Frame::new()
            .fill(surface())
            .inner_margin(16)
            .corner_radius(10)
            .show(ui, |ui| {
                ui.set_min_width(width);
                ui.horizontal_wrapped(|ui| {
                    ui.heading(RichText::new(t("01   标定与分组")).size(18.).color(ink()));
                    ui.separator();
                    ui.label(t("实际长度 (µm)"));
                    ui.add(
                        egui::TextEdit::singleline(&mut self.common)
                            .desired_width(90.)
                            .min_size(Vec2::new(90., 28.))
                            .hint_text(t("标尺 µm")),
                    );
                    if ui.button(t("确认勾选图的标尺同长并补齐")).clicked() {
                        if let Err(e) = self.assign_length() {
                            self.status = e;
                        }
                    }
                    if ui.button(t("按当前视野统一分割参数")).clicked() {
                        let s = self.views[self.active].settings;
                        for v in self
                            .views
                            .iter_mut()
                            .filter(|v| v.included && v.changes.is_empty() && v.settings != s)
                        {
                            v.settings = s;
                            v.grains = None;
                            v.clear_review();
                            v.material.grains = false;
                            v.picks.clear();
                            v.texture = None;
                        }
                        self.status =
                            t("已同步粒径范围、阈值偏移与分割选项，保留手动修正视野").into();
                    }
                });
                egui::ScrollArea::vertical()
                    .id_salt("fields")
                    .max_height(260.)
                    .show(ui, |ui| {
                        egui::Grid::new("fields-table")
                            .striped(true)
                            .min_row_height(34.)
                            .spacing([gap, 5.])
                            .show(ui, |ui| {
                                for t in [
                                    t("纳入"),
                                    t("文件 / 面板"),
                                    t("组名"),
                                    "µm/px",
                                    t("颗粒数"),
                                    t("修正"),
                                    t("检查"),
                                ] {
                                    ui.strong(t);
                                }
                                ui.end_row();
                                let mut jump = None;
                                for (i, v) in self.views.iter_mut().enumerate() {
                                    ui.checkbox(&mut v.included, "");
                                    ui.add_sized(
                                        [240., 30.],
                                        egui::Label::new(v.title())
                                            .truncate()
                                            .halign(egui::Align::Min),
                                    );
                                    ui.add(
                                        egui::TextEdit::singleline(&mut v.group)
                                            .char_limit(14)
                                            .desired_width(172.)
                                            .min_size(Vec2::new(172., 28.)),
                                    );
                                    ui.label(
                                        v.calibration()
                                            .ok()
                                            .flatten()
                                            .map_or(t("未标定").into(), |x| format!("{x:.8}")),
                                    );
                                    ui.label(
                                        v.grains.as_ref().map_or(t("待分析").into(), |a| {
                                            a.report.particles.len().to_string()
                                        }),
                                    );
                                    ui.label(v.changes.len().to_string());
                                    if ui
                                        .button(if self.active == i {
                                            t("当前图")
                                        } else {
                                            t("查看")
                                        })
                                        .clicked()
                                    {
                                        jump = Some(i);
                                    }
                                    ui.end_row();
                                }
                                if let Some(i) = jump {
                                    self.views[self.active].texture = None;
                                    self.active = i;
                                    self.compare = false;
                                }
                            });
                    });
                ui.horizontal_wrapped(|ui| {
                    if ui
                        .add(
                            egui::Button::new(
                                RichText::new(t("开始批量识别")).color(Color32::WHITE),
                            )
                            .fill(TEAL),
                        )
                        .clicked()
                    {
                        match self.validate(false) {
                            Err(e) => self.status = e,
                            Ok(()) => {
                                self.queue = self
                                    .views
                                    .iter()
                                    .enumerate()
                                    .filter_map(|(i, v)| {
                                        (v.included && v.grains.is_none()).then_some(i)
                                    })
                                    .collect();
                                self.status = bi_format!(
                                    "待分析 {} 个视野 · 保留已有结果",
                                    "{} fields queued. Existing results retained.",
                                    self.queue.len()
                                );
                                ui.ctx().request_repaint();
                            }
                        }
                    }
                    ui.label(bi_format!(
                        "已选 {} 个视野",
                        "{} fields selected",
                        self.selected().count()
                    ));
                    if ui.button(t("导出报告、图表与数据")).clicked() {
                        if let Err(e) = self.validate(true) {
                            self.status = e;
                        } else if let Some(dir) = rfd::FileDialog::new().pick_folder() {
                            self.status = match self.export_set(&dir) {
                                Ok(p) => bi_format!("已保存到 {}", "Saved to {}", p.display()),
                                Err(e) => bi_format!("导出未完成 · {e}", "Export incomplete · {e}"),
                            };
                        }
                    }
                });
            });
        ui.add_space(6.);
        egui::Frame::new()
            .fill(surface())
            .inner_margin(16)
            .corner_radius(10)
            .show(ui, |ui| {
                ui.set_min_width(width);
                self.display_results(ui, width);
            });
    }
    fn display_results(&mut self, ui: &mut egui::Ui, width: f32) {
        ui.heading(RichText::new(t("02   组间粒径分布")).size(18.).color(ink()));
        ui.label(t(
            "按颗粒数量合并统计，单位 µm。色带为 D10 至 D90，竖线为 D50。视野数不代表独立样品数。",
        ));
        if let Err(e) = self.validate(true) {
            ui.label(e);
            return;
        }
        self.refresh_summary();
        let summary = &self.summary_cache.as_ref().unwrap().result;
        let first = self.selected().next().unwrap();
        if self.selected().any(|v| {
            v.settings != first.settings
                || v.legacy != first.legacy
                || v.grain_mask != first.grain_mask
        }) {
            ui.colored_label(
                warn(),
                t("注意：选中视野的参数、标定模式或标注屏蔽设置不一致。"),
            );
        }
        let plot = (width - 840.).clamp(190., 440.);
        let spacing = ((width - plot - 535.) / 8.).clamp(12., 46.);
        egui::Grid::new("summary")
            .striped(true)
            .min_row_height(36.)
            .spacing([spacing, 6.])
            .show(ui, |ui| {
                for t in [
                    t("组名"),
                    t("视野"),
                    t("颗粒"),
                    t("平均"),
                    "D10",
                    "D50",
                    "D90",
                ] {
                    ui.strong(t);
                }
                ui.strong(format!("0 – {:.3} µm", summary.upper_um));
                ui.strong(t("频率分布 / 10 组"));
                ui.end_row();
                for (index, g) in summary.groups.iter().enumerate() {
                    let palette = [
                        accent(),
                        if dark() {
                            Color32::from_rgb(117, 177, 255)
                        } else {
                            Color32::from_rgb(50, 98, 182)
                        },
                        if dark() {
                            Color32::from_rgb(196, 154, 255)
                        } else {
                            Color32::from_rgb(125, 78, 171)
                        },
                        warn(),
                    ];
                    let accent = palette[index % palette.len()];
                    ui.colored_label(accent, RichText::new(&g.name).strong());
                    ui.label(g.fields.to_string());
                    ui.label(g.count.to_string());
                    if let (Some(m), Some([l, d, h])) = (g.mean, g.quantiles) {
                        for v in [m, l, d, h] {
                            ui.label(format!("{v:.4}"));
                        }
                        let (rect, _) =
                            ui.allocate_exact_size(Vec2::new(plot, 24.), egui::Sense::hover());
                        let x = |v: f64| rect.left() + rect.width() * (v / summary.upper_um) as f32;
                        let y = rect.center().y;
                        ui.painter().line_segment(
                            [rect.left_center(), rect.right_center()],
                            Stroke::new(2_f32, Color32::LIGHT_GRAY),
                        );
                        ui.painter().line_segment(
                            [Pos2::new(x(l), y), Pos2::new(x(h), y)],
                            Stroke::new(8_f32, accent),
                        );
                        ui.painter().line_segment(
                            [Pos2::new(x(d), y - 10.), Pos2::new(x(d), y + 10.)],
                            Stroke::new(4_f32, ink()),
                        );
                        let (bars, resp) =
                            ui.allocate_exact_size(Vec2::new(146., 32.), egui::Sense::hover());
                        for (i, n) in g.bins.iter().enumerate() {
                            let x = bars.left() + i as f32 * 14.6;
                            let h = *n as f32 / g.count as f32 * 32.;
                            ui.painter().rect_filled(
                                egui::Rect::from_min_size(
                                    Pos2::new(x, bars.bottom() - h),
                                    Vec2::new(12., h),
                                ),
                                2.,
                                accent,
                            );
                        }
                        if let Some(p) = resp.hover_pos() {
                            let k = (((p.x - bars.left()) / 14.6) as usize).min(9);
                            let step = summary.upper_um / 10.;
                            resp.on_hover_text(bi_format!(
                                "{:.3} – {:.3} µm    {} 个",
                                "{:.3} – {:.3} µm    n = {}",
                                k as f64 * step,
                                (k + 1) as f64 * step,
                                g.bins[k]
                            ));
                        }
                    } else {
                        ui.label(t("无入选颗粒"));
                    }
                    ui.end_row();
                }
            });
    }
}

#[cfg(test)]
impl Workspace {
    pub(super) fn check_cached(&mut self, expected: bool) {
        assert_eq!(
            self.summary_cache.as_ref().is_some_and(|c| c.matches(self)),
            expected
        );
        self.refresh_summary();
        assert!(self.summary_cache.as_ref().unwrap().matches(self));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn prevents_duplicate_field_and_stale_calibration() {
        let mut w = Workspace::default();
        for i in 0..2 {
            let f = crate::roi::Frame {
                w: 100,
                h: 100,
                bits: 8,
                gray: vec![80; 10000],
                rgb: vec![80; 30000],
            };
            let mut v = Lab::view("test.png".into(), f, [0, 100, 0, 100], i, true);
            v.scale = "0.1".into();
            w.views.push(v);
        }
        assert!(w.validate(false).is_err());
        w.views[0].included = false;
        assert!(w.validate(false).is_ok());
        assert!(w.validate(true).is_err());
        let v = &mut w.views[1];
        std::sync::Arc::make_mut(v.frame.as_mut().unwrap()).gray[2500..5000].fill(180);
        v.measure_grains().unwrap();
        v.scale = "0.2".into();
        v.invalidate();
        assert!(v.grains.is_none());
        v.scale.clear();
        assert!(w.validate(false).is_err());
    }

    #[test]
    #[ignore = "explicit local image and bar length required"]
    fn local_edit_roundtrip() {
        let mut ws = Workspace {
            views: vec![Lab::empty()],
            common: std::env::var("LAB_TEST_UM").unwrap(),
            ..Default::default()
        };
        ws.open(PathBuf::from(std::env::var_os("LAB_TEST_IMAGE").unwrap()));
        ws.assign_length().unwrap();
        let mut tested = 0;
        for v in ws.views.iter_mut().filter(|v| v.included) {
            v.measure_grains().unwrap();
            let a = v.grains.as_ref().unwrap();
            let original = a.labels.clone();
            let previous = serde_json::to_vec(&a.report).unwrap();
            let p = &a.report.particles[0];
            let count = a.report.particles.len();
            let i = original
                .iter()
                .position(|&id| id as usize == p.mask_index + 1)
                .unwrap();
            let w = v.frame.as_ref().unwrap().w;
            v.picks = vec![[(i % w) as f64 + 0.5, (i / w) as f64 + 0.5]];
            v.mode = Tool::Exclude;
            v.correct();
            assert_eq!(v.grains.as_ref().unwrap().report.particles.len(), count - 1);
            v.undo_grain();
            assert_eq!(original, v.grains.as_ref().unwrap().labels);
            assert_eq!(
                previous,
                serde_json::to_vec(&v.grains.as_ref().unwrap().report).unwrap()
            );
            tested += 1;
        }
        assert!(tested > 0);
        println!("Verified {tested} fields");
    }
}
