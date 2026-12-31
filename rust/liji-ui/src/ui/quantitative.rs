use super::*;
use charts::material::{stats, Stats};
use liji_project::SavedRoi;
use serde::Serialize;
use std::{fmt::Write, fs, path::Path};

#[derive(Serialize)]
pub(super) struct Local {
    valid_px: usize,
    threshold: u16,
    target_percent: f64,
    area_um2: Option<f64>,
    particle_ids: Option<Vec<usize>>,
    particles: Option<Stats>,
    density_per_um2: Option<f64>,
    pores: Option<Distribution>,
}
#[derive(Serialize)]
struct Distribution {
    complete: usize,
    truncated: usize,
    diameters: Vec<f64>,
    summary: Option<Stats>,
    bins: [usize; 10],
    upper: f64,
}
impl Distribution {
    fn from(s: &roi::Stats) -> Self {
        let summary = stats(&s.diameters);
        let upper = summary.as_ref().map_or(0., |a| a.max);
        let mut bins = [0; 10];
        for &d in &s.diameters {
            bins[((d / upper * 10.) as usize).min(9)] += 1;
        }
        Self {
            complete: s.diameters.len(),
            truncated: s.components.len() - s.diameters.len(),
            diameters: s.diameters.clone(),
            summary,
            bins,
            upper,
        }
    }
}
fn val(x: Option<f64>) -> String {
    x.map(|v| format!("{v:.5}")).unwrap_or_else(|| "—".into())
}
impl Lab {
    fn local(&self, s: &SavedRoi) -> Result<Local, &'static str> {
        let f = self.frame.as_ref().ok_or("Missing frame")?;
        let mut r = s.region.clone();
        r.scale = self.calibration()?;
        let mask = if s.mask {
            self.bar.as_ref().map(|b| b.mask(f, self.legacy))
        } else {
            None
        };
        let m = roi::masks(f, &r, mask.as_deref())?;
        let mut ids = vec![];
        let mut sizes = vec![];
        if let Some(a) = &self.grains {
            let mut outside =
                vec![false; a.report.particles.last().map_or(1, |p| p.mask_index + 2)];
            if s.complete_only {
                for (&id, &ok) in a.labels.iter().zip(&m.valid) {
                    if ok == 0 && (id as usize) < outside.len() {
                        outside[id as usize] = true;
                    }
                }
            }
            for p in &a.report.particles {
                let [x, y] = p.center_xy;
                let inside = if s.complete_only {
                    !outside[p.mask_index + 1] && !p.touches_border
                } else {
                    m.valid[y.round() as usize * f.w + x.round() as usize] != 0
                };
                if inside {
                    ids.push(p.mask_index);
                    sizes.push(p.diameter_um);
                }
            }
        }
        let area = r.scale.map(|v| v * v * m.stats.valid as f64);
        Ok(Local {
            valid_px: m.stats.valid,
            threshold: m.stats.threshold,
            target_percent: m.stats.percent,
            area_um2: area,
            particles: stats(&sizes),
            density_per_um2: area
                .filter(|_| self.grains.is_some())
                .map(|a| ids.len() as f64 / a),
            particle_ids: self.grains.is_some().then_some(ids),
            pores: s.pores.then(|| Distribution::from(&m.stats)),
        })
    }
    pub(super) fn local_controls(&mut self, ui: &mut egui::Ui) {
        ui.separator();
        ui.horizontal(|ui| {
            ui.strong(lang("多区域对比", "ROI comparison"));
            ui.small(format!("{}/32", self.regions.len()));
        });
        ui.checkbox(
            &mut self.complete_only,
            lang(
                "只计完整颗粒（默认按质心）",
                "Whole particles only (default by centroid)",
            ),
        );
        if self.result.is_some() {
            ui.checkbox(
                &mut self.material.pores,
                lang(
                    "已确认当前区域目标为孔隙",
                    "Confirm pore phase for current ROI",
                ),
            );
        }
        ui.small(lang("每区独立计算阈值和面积率。颗粒来自整图识别，重叠区域分别计数。","Local thresholds and fractions. Field particles count separately in overlapping regions."));
        ui.horizontal_wrapped(|ui| {
            if ui
                .add_enabled(
                    self.result.is_some()
                        && !self.region.points.is_empty()
                        && self.regions.len() < 32
                        && self.pending.is_empty(),
                    egui::Button::new(lang("＋ 保存当前 ROI", "＋ Pin ROI")),
                )
                .clicked()
            {
                self.regions.push(SavedRoi {
                    region: self.region.clone(),
                    mask: self.mask,
                    complete_only: self.complete_only,
                    pores: self.material.pores,
                });
                self.local_rows.clear();
            }
            if !self.regions.is_empty() && ui.button(lang("刷新对比", "Compare")).clicked() {
                match self
                    .regions
                    .iter()
                    .map(|s| self.local(s))
                    .collect::<Result<Vec<_>, _>>()
                {
                    Ok(rows) => self.local_rows = rows,
                    Err(e) => {
                        self.local_rows.clear();
                        self.note = e.into();
                    }
                }
            }
        });
        let mut remove = None;
        for i in 0..self.regions.len() {
            ui.horizontal(|ui| {
                let s = &self.regions[i];
                ui.strong(format!("ROI {}", i + 1));
                ui.small(if s.complete_only {
                    lang("完整", "Whole")
                } else {
                    lang("质心", "Center")
                });
                if ui
                    .add_enabled(
                        self.pending.is_empty(),
                        egui::Button::new(lang("载入", "Load")),
                    )
                    .clicked()
                {
                    self.roi_history.push(self.region.clone());
                    self.region = s.region.clone();
                    self.mask = s.mask;
                    self.complete_only = s.complete_only;
                    let pores = s.pores;
                    self.auto = self.region.threshold.is_none();
                    if let Some(t) = self.region.threshold {
                        self.level = t.to_string();
                    }
                    self.invalidate();
                    match self.analyze() {
                        Ok(()) => self.material.pores = pores,
                        Err(e) => self.note = e.into(),
                    }
                }
                if ui.small_button(lang("移除", "Remove")).clicked() {
                    remove = Some(i);
                }
            });
            if let Some(row) = self.local_rows.get(i) {
                ui.label(format!(
                    "{} px²  ·  T {}  ·  {:.3}%",
                    row.valid_px, row.threshold, row.target_percent
                ));
                if let Some(ids) = &row.particle_ids {
                    ui.small(format!(
                        "n {}  ·  D50 {} µm  ·  {} /µm²",
                        ids.len(),
                        val(row.particles.as_ref().map(|a| a.d10_d50_d90[1])),
                        val(row.density_per_um2)
                    ));
                }
                if let Some(p) = &row.pores {
                    ui.small(format!(
                        "{} {}  ·  D50 {} {}",
                        lang("完整孔", "Pores"),
                        p.complete,
                        val(p.summary.as_ref().map(|a| a.d10_d50_d90[1])),
                        if row.area_um2.is_some() { "µm" } else { "px" }
                    ));
                }
            }
        }
        if let Some(i) = remove {
            self.regions.remove(i);
            self.local_rows.clear();
        }
    }
    pub(super) fn pore_panel(&self, ui: &mut egui::Ui) {
        let Some(r) = &self.result else { return };
        let d = Distribution::from(&r.stats);
        let unit = if r.stats.area.is_some() { "µm" } else { "px" };
        ui.label(bi_format!(
            "完整孔 {}  ·  截断孔 {}（不计孔径）",
            "Complete {}  ·  Truncated {} (excluded)",
            d.complete,
            d.truncated
        ));
        if let Some(s) = d.summary {
            let [a, b, c] = s.d10_d50_d90;
            ui.small(format!(
                "D10 / D50 / D90    {a:.4} / {b:.4} / {c:.4} {unit}"
            ));
            ui.small(format!(
                "{} {:.4}  ·  Max {:.4} {unit}",
                lang("均值", "Mean"),
                s.mean,
                s.max
            ));
            let (rect, _) =
                ui.allocate_exact_size(Vec2::new(ui.available_width(), 54.), egui::Sense::hover());
            let step = rect.width() / 10.;
            let peak = *d.bins.iter().max().unwrap() as f32;
            for (i, n) in d.bins.into_iter().enumerate() {
                let x = rect.left() + step * i as f32;
                ui.painter().rect_filled(
                    egui::Rect::from_min_max(
                        Pos2::new(x, rect.bottom() - 52. * n as f32 / peak),
                        Pos2::new(x + step - 2., rect.bottom()),
                    ),
                    2.,
                    accent(),
                );
            }
            ui.small(format!(
                "0 – {:.5} {unit}  ·  {}",
                d.upper,
                lang("等宽 10 组 · 按数量", "10 equal bins · counts")
            ));
        }
    }
    pub(super) fn quantitative_export(
        &self,
        dir: &Path,
        profiles: &[(usize, f64, Vec<Option<f64>>)],
    ) -> Result<(), String> {
        let regions = self
            .regions
            .iter()
            .map(|s| self.local(s))
            .collect::<Result<Vec<_>, _>>()?;
        let pores = self
            .result
            .as_ref()
            .filter(|_| self.material.pores)
            .map(|r| Distribution::from(&r.stats));
        let mut csv=String::from("scan,unit,valid,total,mean,sample_sd,cv_percent,min,min_position,max,max_position,range\n");
        let unit = if self.calibration()?.is_some() {
            "um"
        } else {
            "px"
        };
        for (i, step, xs) in profiles {
            if let Some(s) = stats(&xs.iter().flatten().copied().collect::<Vec<_>>()) {
                let pos = |v| xs.iter().position(|x| *x == Some(v)).unwrap() as f64 * step;
                writeln!(
                    csv,
                    "{i},{unit},{},{},{},{},{},{},{},{},{},{}",
                    s.n,
                    xs.len(),
                    s.mean,
                    s.sd.map(|v| v.to_string()).unwrap_or_default(),
                    s.sd.map(|v| (100. * v / s.mean).to_string())
                        .unwrap_or_default(),
                    s.min,
                    pos(s.min),
                    s.max,
                    pos(s.max),
                    s.max - s.min
                )
                .unwrap();
            } else {
                writeln!(csv, "{i},{unit},0,{},,,,,,,,", xs.len()).unwrap();
            }
        }
        let save =
            |name: &str, text: String| fs::write(dir.join(name), text).map_err(|e| e.to_string());
        save("uniformity.csv", csv)?;
        let mut tab=String::from("roi,rule,valid_px,valid_um2,threshold,target_percent,particles,particles_per_um2,mean_um,d10_um,d50_um,d90_um,complete_pores,truncated_pores,pore_unit,pore_mean,pore_d50\n");
        let number = |x: Option<f64>| x.map(|v| v.to_string()).unwrap_or_default();
        for (i, (row, config)) in regions.iter().zip(&self.regions).enumerate() {
            let a = row.particles.as_ref();
            let pore = row.pores.as_ref();
            let st = pore.and_then(|v| v.summary.as_ref());
            let fields = [
                (i + 1).to_string(),
                if config.complete_only {
                    "whole".into()
                } else {
                    "centroid".into()
                },
                row.valid_px.to_string(),
                number(row.area_um2),
                row.threshold.to_string(),
                row.target_percent.to_string(),
                row.particle_ids
                    .as_ref()
                    .map(|v| v.len().to_string())
                    .unwrap_or_default(),
                number(row.density_per_um2),
                number(a.map(|x| x.mean)),
                number(a.map(|x| x.d10_d50_d90[0])),
                number(a.map(|x| x.d10_d50_d90[1])),
                number(a.map(|x| x.d10_d50_d90[2])),
                pore.map(|x| x.complete.to_string()).unwrap_or_default(),
                pore.map(|x| x.truncated.to_string()).unwrap_or_default(),
                unit.to_string(),
                number(st.map(|x| x.mean)),
                number(st.map(|x| x.d10_d50_d90[1])),
            ];
            writeln!(tab, "{}", fields.join(",")).unwrap();
        }
        save("regions.csv", tab)?;
        if let Some(a) = &self.grains {
            a.report
                .csv(
                    fs::File::create_new(dir.join("morphology.csv")).map_err(|e| e.to_string())?,
                    self.index,
                )
                .map_err(|e| e.to_string())?;
        }
        let mut bins = String::from(
            "roi,unit,lower_inclusive,upper,last_bin_inclusive,count,complete,truncated\n",
        );
        for (i, d) in std::iter::once(pores.as_ref())
            .chain(regions.iter().map(|r| r.pores.as_ref()))
            .enumerate()
        {
            if let Some(d) = d {
                for (j, n) in d.bins.iter().enumerate() {
                    writeln!(
                        bins,
                        "{i},{unit},{},{},{jlast},{n},{},{}",
                        d.upper * j as f64 / 10.,
                        d.upper * (j + 1) as f64 / 10.,
                        d.complete,
                        d.truncated,
                        jlast = j == 9
                    )
                    .unwrap();
                }
            }
        }
        save("pores.csv", bins)?;
        let doc = serde_json::json!({"unit":unit,"um_per_px":self.calibration()?,"saved":self.regions,"regions":regions,"current_pores":pores});
        save(
            "regions.json",
            serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())?,
        )
    }
}

impl Lab {
    pub(super) fn morphology_table(&mut self, ctx: &egui::Context) {
        let Some(a) = &self.grains else { return };
        let items = &a.report.particles;
        egui::TopBottomPanel::bottom("morphology")
            .resizable(true)
            .default_height(182.)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    ui.strong(lang("颗粒形貌", "Particle morphology"));
                    ui.label(format!("n = {}", items.len()));
                    ui.small(lang(
                        "长度 µm · 面积 µm² · 角度 °  |  点击行定位，查看模式点图选行",
                        "µm · µm² · degrees  |  Select a row or click the image in Inspect mode",
                    ));
                    if ui.small_button(lang("收起", "Hide")).clicked() {
                        self.table_open = false;
                    }
                });

                let cols = if english() {
                    [
                        "ID",
                        "ECD",
                        "Area",
                        "Perimeter",
                        "F max",
                        "F min",
                        "Aspect",
                        "Circularity",
                        "Solidity",
                        "Ecc.",
                        "Angle",
                        "Major",
                        "Minor",
                    ]
                } else {
                    [
                        "编号",
                        "等效直径",
                        "面积",
                        "周长",
                        "最大 F",
                        "最小 F",
                        "长宽比",
                        "圆形度",
                        "实心度",
                        "偏心率",
                        "方向",
                        "长轴",
                        "短轴",
                    ]
                };
                egui::ScrollArea::horizontal().show(ui, |ui| {
                    let width = ui.available_width().max(1001.);
                    let cell = width / 13.;
                    let h = 23.;
                    let (header, _) =
                        ui.allocate_exact_size(Vec2::new(width, h), egui::Sense::hover());
                    for (j, label) in cols.iter().enumerate() {
                        ui.painter().text(
                            Pos2::new(header.left() + (j as f32 + 0.5) * cell, header.center().y),
                            egui::Align2::CENTER_CENTER,
                            label,
                            egui::FontId::proportional(13.),
                            accent(),
                        );
                    }
                    let mut scroll = egui::ScrollArea::vertical().auto_shrink([false, false]);
                    if self.reveal {
                        let y = self.selected_particle.unwrap_or_default() as f32
                            * (h + ui.spacing().item_spacing.y);
                        scroll = scroll
                            .vertical_scroll_offset((y - ui.available_height() * 0.4).max(0.));
                        self.reveal = false;
                    }
                    scroll.show_rows(ui, h, items.len(), |ui, range| {
                        for i in range {
                            let p = &items[i];
                            let m = &p.shape;
                            let (rect, response) =
                                ui.allocate_exact_size(Vec2::new(width, h), egui::Sense::click());
                            if response.clicked() {
                                self.selected_particle = Some(i);
                                self.locate = true;
                            }
                            let selected = self.selected_particle == Some(i);
                            if selected || response.hovered() || i % 2 == 0 {
                                ui.painter().rect_filled(
                                    rect,
                                    3.,
                                    if selected {
                                        TEAL
                                    } else if response.hovered() {
                                        ui.visuals().widgets.hovered.bg_fill
                                    } else {
                                        tint()
                                    },
                                );
                            }
                            let cells = [
                                p.mask_index.to_string(),
                                format!("{:.4}", p.diameter_um),
                                format!("{:.4}", p.area_um2),
                                format!("{:.4}", m.perimeter_um),
                                format!("{:.4}", m.max_feret_um),
                                format!("{:.4}", m.min_feret_um),
                                format!("{:.3}", m.aspect_ratio),
                                format!("{:.3}", m.circularity),
                                format!("{:.3}", m.solidity),
                                format!("{:.3}", m.eccentricity),
                                m.angle_deg
                                    .map(|a| format!("{a:.2}"))
                                    .unwrap_or_else(|| "—".into()),
                                format!("{:.4}", m.major_um),
                                format!("{:.4}", m.minor_um),
                            ];
                            for (j, v) in cells.iter().enumerate() {
                                ui.painter().text(
                                    Pos2::new(
                                        rect.left() + (j as f32 + 0.5) * cell,
                                        rect.center().y,
                                    ),
                                    egui::Align2::CENTER_CENTER,
                                    v,
                                    egui::FontId::monospace(12.),
                                    if selected { Color32::WHITE } else { ink() },
                                );
                            }
                        }
                    });
                });
            });
    }
}
