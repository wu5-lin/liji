use super::*;

pub(super) fn configure(ctx: &egui::Context, smoke: Option<&std::path::Path>) {
    let flag = |name: &str| smoke.is_some_and(|d| d.join(name).exists());
    let pref = preferences::load(smoke);
    locale::set(
        pref.english || flag("english.flag"),
        pref.dark || flag("dark-theme.flag"),
        ctx,
    );
    ctx.style_mut_of(egui::Theme::Dark, |s| {
        s.spacing.item_spacing = Vec2::new(10., 7.);
        s.spacing.interact_size.y = 32.;
        s.spacing.button_padding = Vec2::new(10., 7.);
        for font in s.text_styles.values_mut() {
            font.size += 2.;
        }
        let v = &mut s.visuals;
        v.panel_fill = Color32::from_rgb(16, 25, 37);
        v.window_fill = Color32::from_rgb(27, 39, 53);
        v.faint_bg_color = Color32::from_rgb(30, 44, 60);
        v.extreme_bg_color = Color32::from_rgb(13, 22, 33);
        v.widgets.inactive.weak_bg_fill = Color32::from_rgb(43, 61, 80);
        v.widgets.inactive.fg_stroke.color = Color32::from_rgb(219, 234, 246);
        v.widgets.noninteractive.fg_stroke.color = Color32::from_rgb(212, 226, 240);
        v.widgets.hovered.weak_bg_fill = Color32::from_rgb(48, 78, 95);
        v.widgets.inactive.corner_radius = egui::CornerRadius::same(6);
        v.widgets.hovered.corner_radius = egui::CornerRadius::same(6);
        v.selection.bg_fill = Color32::from_rgb(17, 99, 92);
        v.selection.stroke.color = Color32::WHITE;
    });
}

impl Workspace {
    pub(super) fn preferences(&mut self, ui: &mut egui::Ui) {
        let mut toggle = |label: &str| {
            ui.add(
                egui::Button::new(RichText::new(label).color(Color32::WHITE).strong())
                    .fill(Color32::from_rgb(48, 74, 94)),
            )
            .clicked()
        };
        let change_lang = toggle(lang("English", "中文"));
        let change_theme = toggle(lang(
            if dark() { "浅色" } else { "深色" },
            if dark() { "Light" } else { "Dark" },
        ));
        if change_lang || change_theme {
            locale::set(english() ^ change_lang, dark() ^ change_theme, ui.ctx());
            if let Err(e) = preferences::store() {
                self.failures.push(format!(
                    "{} · {e}",
                    lang("偏好设置未保存", "Preferences not saved")
                ));
            }
        }
    }
    fn switch_field(&mut self, index: usize) {
        if index == self.active {
            return;
        }
        let v = &mut self.views[self.active];
        v.texture = None;
        v.studio.release_cache();
        self.active = index;
    }
    pub(super) fn field_browser(&mut self, ctx: &egui::Context) -> bool {
        if self.views[self.active].frame.is_none() {
            return false;
        }
        if !ctx.wants_keyboard_input() {
            let i = self.active;
            if ctx.input(|k| k.key_pressed(egui::Key::PageUp)) {
                self.switch_field(i.saturating_sub(1));
            }
            if ctx.input(|k| k.key_pressed(egui::Key::PageDown)) {
                self.switch_field((i + 1).min(self.views.len() - 1));
            }
            if ctx.input(|k| k.key_pressed(egui::Key::F)) {
                self.views[self.active].zoom = 1.;
            }
        }
        if self.hide_browser
            || ctx.screen_rect().width() < 1100.
            || self.views[self.active].studio.open
        {
            return false;
        }
        egui::SidePanel::left("fields")
            .default_width(200.)
            .width_range(166.0..=285.)
            .resizable(true)
            .frame(egui::Frame::new().fill(surface()).inner_margin(13))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new(lang("项目视野", "Project fields"))
                            .size(18.)
                            .color(ink())
                            .strong(),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.colored_label(accent(), self.views.len().to_string());
                    });
                });
                ui.small(lang("PgUp / PgDn  切换视野", "PgUp / PgDn  Navigate"));
                ui.separator();
                let mut target = self.active;
                egui::ScrollArea::vertical()
                    .id_salt("sources")
                    .show(ui, |ui| {
                        for (i, v) in self.views.iter().enumerate() {
                            if v.index == 0 {
                                ui.add_space(6.);
                                let name = v
                                    .file
                                    .as_ref()
                                    .and_then(|p| p.file_name())
                                    .unwrap_or_default()
                                    .to_string_lossy();
                                ui.add(
                                    egui::Label::new(
                                        RichText::new(name.as_ref()).color(ink()).strong(),
                                    )
                                    .truncate(),
                                )
                                .on_hover_text(name.as_ref());
                            }
                            let selected = i == self.active;
                            let title = if v.index == 0 {
                                lang("整图", "Full image").to_owned()
                            } else {
                                format!("P{:02}   {}", v.index, v.group)
                            };
                            let state = if let Some(a) = &v.grains {
                                format!("N = {}", a.report.particles.len())
                            } else if let Some(r) = &v.result {
                                format!("{:.2} %", r.stats.percent)
                            } else if v.calibration().ok().flatten().is_some() {
                                lang("已标定", "Calibrated").into()
                            } else {
                                lang("未标定", "No scale").into()
                            };
                            let card = egui::Frame::new()
                                .fill(if selected {
                                    ui.visuals().selection.bg_fill
                                } else {
                                    tint()
                                })
                                .inner_margin(10)
                                .corner_radius(7)
                                .show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.add(
                                        egui::Label::new(
                                            RichText::new(&title).strong().color(ink()),
                                        )
                                        .truncate(),
                                    );
                                    ui.small(format!(
                                        "{} × {}   ·   {}",
                                        v.bounds[3] - v.bounds[2],
                                        v.bounds[1] - v.bounds[0],
                                        state
                                    ));
                                });
                            let response = ui
                                .interact(card.response.rect, ui.id().with(i), egui::Sense::click())
                                .on_hover_text(v.title());
                            if selected || response.hovered() {
                                let r = response.rect;
                                ui.painter().rect_filled(
                                    egui::Rect::from_min_size(r.min, Vec2::new(3., r.height())),
                                    2.,
                                    accent(),
                                );
                            }
                            if response.clicked() {
                                target = i;
                            }
                        }
                    });
                self.switch_field(target);
            });
        true
    }
}
impl Lab {
    pub(super) fn measurements_bar(&self, ctx: &egui::Context) {
        if self.frame.is_none() || ctx.screen_rect().height() < 630. {
            return;
        }
        egui::TopBottomPanel::bottom("readout")
            .frame(egui::Frame::new().fill(surface()).inner_margin(10))
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let metric = |ui: &mut egui::Ui, name: &str, value: String| {
                        ui.vertical(|ui| {
                            ui.small(name);
                            ui.label(RichText::new(value).color(ink()).strong().size(17.));
                        });
                        ui.separator();
                    };
                    metric(
                        ui,
                        lang("当前视野", "Field"),
                        if self.index == 0 {
                            lang("整图", "Full image").into()
                        } else {
                            format!("P{:02}", self.index)
                        },
                    );
                    if let Some(a) = &self.grains {
                        let r = &a.report;
                        let fmt = |x: Option<f64>| x.map_or("—".into(), |x| format!("{x:.4} µm"));
                        metric(
                            ui,
                            lang("入选颗粒", "Particles"),
                            r.particles.len().to_string(),
                        );
                        metric(ui, "D50", fmt(r.d10_d50_d90_um.map(|v| v[1])));
                        metric(ui, lang("平均粒径", "Mean size"), fmt(r.mean_um));
                        if ui.available_width() > 280. {
                            let (rect, response) =
                                ui.allocate_exact_size(Vec2::new(107., 35.), egui::Sense::hover());
                            let peak = *r.histogram.iter().max().unwrap_or(&0).max(&1) as f32;
                            for (i, &n) in r.histogram.iter().enumerate() {
                                let x = rect.min.x + 11. * i as f32;
                                let h = n as f32 / peak * rect.height();
                                ui.painter().rect_filled(
                                    egui::Rect::from_min_size(
                                        Pos2::new(x, rect.max.y - h),
                                        Vec2::new(8., h),
                                    ),
                                    1.,
                                    accent(),
                                );
                            }
                            response.on_hover_text(t("频率分布 / 10 组"));
                            ui.separator();
                        }
                    }
                    if ui.available_width() > 220. {
                        metric(
                            ui,
                            lang("目标面积占比", "ROI fraction"),
                            self.result
                                .as_ref()
                                .map_or("—".into(), |r| format!("{:.3} %", r.stats.percent)),
                        );
                    }
                    if ui.available_width() > 125. {
                        metric(ui, t("测量记录"), self.records.len().to_string());
                    }
                });
            });
    }
}
