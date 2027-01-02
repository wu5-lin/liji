use super::*;
use charts::material::{intercepts, stats, Budget, Stats};
use liji_export::{figure, Series};
use serde_json::json;
use std::{fmt::Write, fs, path::Path};
fn scan_values(r: &Reading, s: f64) -> Vec<Option<f64>> {
    r.sections
        .iter()
        .map(|p| p.map(|[a, b]| (a[0] - b[0]).hypot(a[1] - b[1]) * s))
        .collect()
}
fn fmt(x: Option<f64>) -> String {
    x.map_or_else(|| "—".into(), |n| format!("{n:.5}"))
}
fn card(ui: &mut egui::Ui, title: &str, body: impl FnOnce(&mut egui::Ui)) {
    egui::Frame::new()
        .inner_margin(11)
        .corner_radius(8)
        .fill(tint())
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new(title).strong().color(accent()).size(17.));
            body(ui);
        });
}
fn describe(ui: &mut egui::Ui, s: &Stats, unit: &str) {
    let [a, b, c] = s.d10_d50_d90;
    ui.label(
        RichText::new(format!("{:.5} {unit}", s.mean))
            .color(ink())
            .size(22.)
            .strong(),
    );
    ui.small(bi_format!(
        "n = {}    ·    样本 SD {} {unit}",
        "n = {}    ·    Sample SD {} {unit}",
        s.n,
        fmt(s.sd)
    ));
    ui.small(format!("D10 / 50 / 90   {a:.4}   {b:.4}   {c:.4}"));
}
fn uncertainty(m: &liji_project::Material, s: &Stats) -> Option<Budget> {
    if !m.independent {
        return None;
    }
    s.uncertainty(
        m.relative.trim().parse().ok()?,
        m.other.trim().parse().ok()?,
        m.coverage.trim().parse().ok()?,
    )
}
impl Lab {
    fn lengths(&self, kind: &str) -> Vec<(f64, usize)> {
        let Ok(scale) = self.calibration() else {
            return vec![];
        };
        self.records
            .iter()
            .filter(|(q, _, _)| q.kind == kind)
            .filter_map(|(q, r, prev)| {
                let value = if *prev == scale {
                    r.value
                } else {
                    q.read(self.frame.as_ref()?, scale).ok()?.value
                };
                Some((value, q.count))
            })
            .collect()
    }
    fn diameters(&self) -> Vec<f64> {
        self.grains
            .as_ref()
            .map(|a| a.report.particles.iter().map(|p| p.diameter_um).collect())
            .unwrap_or_default()
    }
    fn phase_percent(&self) -> Option<[f64; 3]> {
        let s = &self.result.as_ref()?.stats;
        Some([s.adjacent[0], s.target, s.adjacent[1]].map(|n| 100. * n as f64 / s.valid as f64))
    }
    pub(super) fn material_controls(&mut self, ui: &mut egui::Ui) {
        let calibrated = matches!(self.calibration(), Ok(Some(_)));
        let unit = if calibrated { "µm" } else { "px" };
        if self.calibration().is_err() {
            ui.label(t("请先修正比例尺"));
            return;
        }
        if self.result.is_some()
            && ui
                .checkbox(&mut self.original, t("对照原图 · 隐藏选区填色"))
                .changed()
        {
            self.texture = None;
        }
        card(ui, t("01    薄膜厚度"), |ui| {
            ui.horizontal(|ui| {
                for k in [7, 8, 10] {
                    if ui.selectable_label(self.tool == k, t(TOOLS[k].0)).clicked() {
                        self.tool = k;
                        self.pending.clear();
                    }
                }
                if ui.button(t("撤销")).clicked() {
                    self.undo()
                }
            });
            self.layer_controls(ui);
            if self.tool == 10 || self.tool == 12 {
                ui.horizontal(|ui| {
                    ui.label(t("步距"));
                    ui.add(
                        egui::DragValue::new(&mut self.spacing)
                            .range(1..=999)
                            .suffix(" px"),
                    );
                });
                if self.tool == 10 {
                    ui.small(t("前两点垂直跨过单层薄膜，第三点沿膜面指定扫描终点。"));
                } else {
                    ui.small(lang("两点沿法线跨过所有膜层，两端留背景。第三点沿膜面指定范围。至少两层，每层 ≥3 px。","Cross all layers along the normal with background at both ends. Third click sets travel. At least two layers, each ≥3 px."));
                    if let Ok(scale) = self.calibration() {
                        let unit = if scale.is_some() { "µm" } else { "px" };
                        for (i, (_, r, _)) in self
                            .records
                            .iter()
                            .enumerate()
                            .rev()
                            .filter(|(_, v)| v.0.kind == "stack")
                        {
                            let (valid, total, means) = stack_summary(r, scale.unwrap_or(1.));
                            let sum = means.iter().sum::<f64>();
                            ui.strong(bi_format!(
                                "#{} · 有效 {valid}/{total} · 均值 {sum:.4} {unit}",
                                "#{} · Valid {valid}/{total} · Mean {sum:.4} {unit}",
                                i + 1
                            ));
                            if valid < total {
                                ui.colored_label(
                                    warn(),
                                    lang(
                                        "存在缺测，请复核界面",
                                        "Missing profiles. Review interfaces.",
                                    ),
                                );
                            }
                            for (j, x) in means.iter().enumerate() {
                                ui.add(
                                    egui::ProgressBar::new((x / sum) as f32)
                                        .text(format!("L{}  {x:.4} {unit}", j + 1)),
                                );
                            }
                        }
                    }
                }
            } else if self.tool == 7 {
                self.profile_controls(ui);
                ui.small(t("垂直跨过单层亮带或暗带，起止点均留背景。"));
            } else if self.tool == 8 {
                ui.small(t("沿膜层法线依次点选上下界面。"));
            }
            for (i, (q, r, _)) in self
                .records
                .iter()
                .enumerate()
                .filter(|(_, r)| r.0.kind == "scan")
            {
                let xs = scan_values(r, self.calibration().ok().flatten().unwrap_or(1.));
                let Some(s) = stats(&xs.iter().copied().flatten().collect::<Vec<_>>()) else {
                    continue;
                };
                ui.label(bi_format!(
                    "#{}  均值 {:.5} {unit}  ·  {}/{} 有效",
                    "#{}  Mean {:.5} {unit}  ·  {}/{} valid",
                    i + 1,
                    s.mean,
                    s.n,
                    xs.len()
                ));
                ui.small(bi_format!(
                    "范围 {:.4} – {:.4} {unit}    ·   步距 {} px",
                    "Range {:.4} – {:.4} {unit}    ·   Step {} px",
                    s.min,
                    s.max,
                    q.spacing
                ));
                let step = q.spacing * self.calibration().ok().flatten().unwrap_or(1.);
                let position = |v| xs.iter().position(|x| *x == Some(v)).unwrap() as f64 * step;
                ui.label(format!(
                    "SD {} {unit}  ·  CV {} %",
                    fmt(s.sd),
                    fmt(s.sd.map(|x| 100. * x / s.mean))
                ));
                ui.small(format!(
                    "Δ {:.5} {unit}  ·  Min @ {:.4}  ·  Max @ {:.4} {unit}",
                    s.max - s.min,
                    position(s.min),
                    position(s.max)
                ));
                let (rect, resp) = ui.allocate_exact_size(
                    Vec2::new(ui.available_width(), 74.),
                    egui::Sense::hover(),
                );
                let p = ui.painter_at(rect);
                p.rect_filled(rect, 4., Color32::WHITE);
                let mut prev = None;
                for (j, &t) in xs.iter().enumerate() {
                    let x = rect.left() + rect.width() * j as f32 / (xs.len() - 1) as f32;
                    if let Some(v) = t {
                        let pt = Pos2::new(x, rect.bottom() - 5. - (v / s.max) as f32 * 64.);
                        if let Some(a) = prev {
                            p.line_segment([a, pt], Stroke::new(2_f32, accent()));
                        }
                        p.circle_filled(pt, 1.5, accent());
                        prev = Some(pt);
                    } else {
                        p.line_segment(
                            [
                                Pos2::new(x, rect.bottom()),
                                Pos2::new(x, rect.bottom() - 6.),
                            ],
                            Stroke::new(2_f32, Color32::LIGHT_RED),
                        );
                        prev = None
                    }
                }
                if let Some(pt) = resp.hover_pos() {
                    let j = (((pt.x - rect.left()) / rect.width() * (xs.len() - 1) as f32).round()
                        as usize)
                        .min(xs.len() - 1);
                    resp.on_hover_text(bi_format!(
                        "位置 {:.5} {unit}    厚度 {} {unit}",
                        "Position {:.5} {unit}    Thickness {} {unit}",
                        j as f64 * q.spacing * self.calibration().ok().flatten().unwrap_or(1.),
                        fmt(xs[j])
                    ));
                }
            }
            for (kind, name) in [("film", t("自动")), ("film_manual", t("手动"))] {
                let xs: Vec<_> = self.lengths(kind).iter().map(|x| x.0).collect();
                if let Some(s) = stats(&xs) {
                    ui.label(bi_format!(
                        "{name}  ·  {} 次测量",
                        "{name}  ·  {} measurements",
                        s.n
                    ));
                    describe(ui, &s, unit);
                    if kind == "film" {
                        let mut valid = 0;
                        let mut all = 0;
                        for (_, r, _) in self.records.iter().filter(|r| r.0.kind == "film") {
                            valid += r.sections.iter().flatten().count();
                            all += r.sections.len();
                        }
                        ui.small(bi_format!(
                            "有效截线 {valid}/{all}    ·    每次取有效截线均值",
                            "Valid {valid}/{all}  ·  Mean of valid profiles per reading"
                        ));
                    }
                }
            }
        });
        card(ui, t("02    晶粒尺寸"), |ui| {
            ui.horizontal(|ui| {
                if ui.selectable_label(self.tool == 9, t("晶界截线")).clicked() {
                    self.tool = 9;
                    self.pending.clear();
                }
                ui.add(
                    egui::TextEdit::singleline(&mut self.crossings)
                        .desired_width(112.)
                        .hint_text(t("晶界交点数")),
                );
            });
            if self.tool == 9 {
                ui.small(t("先填交点数，再点选两端。仅计内部穿越，不计相切。"));
            }
            if let Some(t) = intercepts(&self.lengths("intercept")) {
                ui.label(bi_format!(
                    "{} 条线  ·  {} 次穿越  ·  平均截距 {} {unit}",
                    "{} lines · {} crossings · Mean {} {unit}",
                    t.lines,
                    t.crossings,
                    fmt(t.mean)
                ));
            }
            if self.grains.is_some() {
                ui.checkbox(&mut self.material.grains, t("已核实分割对应晶粒"));
                ui.small(if self.material.grains {
                    t("晶粒等效圆直径 · 当前面板")
                } else {
                    t("颗粒等效圆直径 · 当前面板")
                });
                if let Some(s) = stats(&self.diameters()) {
                    describe(ui, &s, "µm");
                } else {
                    ui.small(t("没有入选对象"));
                }
            } else {
                ui.small(t("在“颗粒”中识别并核对轮廓，可统计等效圆直径。"));
            }
        });
        card(ui, t("03    二维孔隙率"), |ui| {
            ui.horizontal(|ui| {
                if ui.checkbox(&mut self.region.dark, t("暗孔")).changed() {
                    self.invalidate()
                }
                if ui.button(t("计算当前 ROI")).clicked() {
                    if let Err(e) = self.analyze() {
                        self.note = e.into()
                    }
                }
            });
            if let Some([lo, p, hi]) = self.phase_percent() {
                ui.checkbox(&mut self.material.pores, t("已核实目标区域为孔隙"));
                if self.material.pores {
                    self.pore_panel(ui);
                }

                ui.label(
                    RichText::new(format!(
                        "{}  {p:.5} %",
                        if self.material.pores {
                            t("孔隙面积率")
                        } else {
                            t("目标面积率")
                        }
                    ))
                    .size(20.)
                    .strong(),
                );
                ui.small(bi_format!(
                    "阈值 −1 / +1 灰度级    {lo:.4} / {hi:.4} %",
                    "Threshold −1 / +1    {lo:.4} / {hi:.4} %"
                ));
                ui.small(t("面积含边界目标，阈值敏感性不等于不确定度。"));
            } else {
                ui.small(t("在 ROI 与几何中设置选区、排除区域和阈值。"));
            }
        });
        card(ui, t("04    膜厚均值不确定度"), |ui| {
            ui.small(t("按同一方法的独立重复测量计算。相邻截线不计为重复。"));
            ui.checkbox(
                &mut self.material.independent,
                t("确认各次测量独立且各分量不相关"),
            );
            let m = &mut self.material;
            for (title, x) in [
                (t("标定相对标准 u (%)"), &mut m.relative),
                (t("其他标准 u (µm)"), &mut m.other),
                (t("包含因子 k"), &mut m.coverage),
            ] {
                ui.horizontal(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(x)
                            .char_limit(32)
                            .desired_width(80.)
                            .hint_text(t("实测")),
                    );
                    ui.label(title);
                });
            }
            let mut shown = false;
            for (kind, title) in [("film", t("自动")), ("film_manual", t("手动"))] {
                let xs: Vec<_> = self.lengths(kind).iter().map(|p| p.0).collect();
                if let Some(b) = stats(&xs)
                    .and_then(|s| uncertainty(&self.material, &s))
                    .filter(|_| calibrated)
                {
                    shown = true;
                    ui.label(format!(
                        "{title}  uA {:.6}   uc {:.6} µm",
                        b.u_repeat, b.combined
                    ));
                    ui.colored_label(
                        accent(),
                        bi_format!(
                            "扩展 U {:.6} µm   k = {}",
                            "Expanded U {:.6} µm   k = {}",
                            b.expanded,
                            b.k
                        ),
                    );
                }
            }
            if !shown {
                ui.small(t("需要标定、至少两次独立测量及完整输入，k 须大于零。"));
            }
        });
        if ui.button(t("导出当前视野论文图表")).clicked() {
            self.export_material_dialog()
        }
    }
    pub(super) fn export_material_dialog(&mut self) {
        if let Some(dir) = rfd::FileDialog::new().pick_folder() {
            self.note = match self.save_materials(&dir) {
                Ok(p) => bi_format!("已导出 · {}", "Exported · {}", p.display()),
                Err(e) => bi_format!("导出未完成 · {e}", "Export incomplete · {e}"),
            };
        }
    }
    pub(super) fn save_materials(&self, parent: &Path) -> Result<PathBuf, String> {
        if !self.pending.is_empty() || !self.picks.is_empty() {
            return Err("请完成当前取点".into());
        }
        let scale = self.calibration()?;
        let f = self.frame.as_ref().ok_or("缺少图像")?;
        let unit = if scale.is_some() { "µm" } else { "px" };
        let mut data = vec![];
        let mut profiles = vec![];
        let mut layers = String::from("record,layer,unit,thickness,total,percent\n");
        let mut layer_html = String::new();
        let mut stack = String::from("record,position,layer,unit,thickness,travel,valid\n");
        let mut has_stack = false;
        let mut sections = String::from("record,section,valid,thickness,unit\n");
        let mut table = String::from("series,index,value,unit,crossings\n");
        let mut series = Vec::new();
        let mut summary = String::from(
            "series,n,mean,sd,min,max,D10,D50,D90,unit,u_repeat,u_scale,u_other,uc,k,U\n",
        );
        let mut figures = Vec::new();
        for (i, (q, _, _)) in self.records.iter().enumerate() {
            if !matches!(
                q.kind.as_str(),
                "film" | "film_manual" | "intercept" | "scan" | "layers" | "stack"
            ) {
                continue;
            }
            let r = q.read(f, scale)?;
            if q.kind == "stack" {
                has_stack = true;
                let factor = scale.unwrap_or(1.);
                let (valid, total, means) = stack_summary(&r, factor);
                let id = i + 1;
                writeln!(layer_html,"<h3>#{id} · Stack / 自动多层 · {:.5} {unit} · {valid}/{total}</h3><p>SD {:.5} {unit}</p>",r.value,r.sd.unwrap_or_default()).unwrap();
                for (k, x) in means.iter().enumerate() {
                    writeln!(layer_html, "<div>L{} · {x:.5} {unit}</div>", k + 1).unwrap();
                }
                for (j, x) in scan_values(&r, factor).into_iter().enumerate() {
                    let pos = j / means.len();
                    let layer = j % means.len() + 1;
                    writeln!(
                        stack,
                        "{id},{},{layer},{unit},{},{},{}",
                        pos + 1,
                        x.map(|v| v.to_string()).unwrap_or_default(),
                        pos as f64 * q.spacing * factor,
                        x.is_some()
                    )
                    .unwrap();
                }
            }
            if q.kind == "layers" {
                let id = i + 1;
                writeln!(
                    layer_html,
                    "<h3>#{id} · Layers / 多层测厚 · {:.4} {unit}</h3>",
                    r.value
                )
                .unwrap();
                for (j, x) in scan_values(&r, scale.unwrap_or(1.))
                    .into_iter()
                    .flatten()
                    .enumerate()
                {
                    let k = j + 1;
                    let percent = x / r.value * 100.;
                    writeln!(layers, "{id},{k},{unit},{x},{},{percent}", r.value).unwrap();
                    writeln!(layer_html,"<div>L{k} <meter max='100' value='{percent}'></meter> {x:.4} {unit} · {percent:.2}%</div>").unwrap();
                }
            }
            if q.kind == "scan" {
                profiles.push((
                    i + 1,
                    q.spacing * scale.unwrap_or(1.),
                    scan_values(&r, scale.unwrap_or(1.)),
                ));
            }
            for (j, pair) in r.sections.iter().enumerate() {
                let t = pair
                    .map(|[a, b]| {
                        ((a[0] - b[0]).hypot(a[1] - b[1]) * scale.unwrap_or(1.)).to_string()
                    })
                    .unwrap_or_default();
                writeln!(
                    sections,
                    "{},{},{},{t},{unit}",
                    i + 1,
                    j + 1,
                    pair.is_some()
                )
                .unwrap();
            }
            data.push(json!({"record":i+1,"query":q,"reading":r}));
        }
        let lines = self.lengths("intercept");
        let line_stats = intercepts(&lines);
        let per_line: Vec<f64> = lines
            .iter()
            .filter(|p| p.1 > 0)
            .map(|(x, n)| *x / *n as f64)
            .collect();
        if !per_line.is_empty() {
            figures.push((
                "intercepts",
                "Grain intercept / nonzero lines",
                format!("Line length per crossing ({unit})"),
                per_line,
                None,
            ));
        }
        for (i, (length, n)) in lines.iter().enumerate() {
            writeln!(table, "intercept,{},{length},{unit},{n}", i + 1).unwrap();
        }
        let grains = if self.material.grains {
            "grains"
        } else {
            "particles"
        };
        for (name, title, xs) in [
            (
                grains,
                if self.material.grains {
                    "Grain size"
                } else {
                    "Particle size"
                },
                self.diameters(),
            ),
            (
                "film",
                "Film thickness / profile means",
                self.lengths("film").iter().map(|p| p.0).collect(),
            ),
            (
                "film-manual",
                "Film thickness / manual",
                self.lengths("film_manual").iter().map(|p| p.0).collect(),
            ),
        ] {
            if xs.is_empty() {
                continue;
            }
            let s = stats(&xs).ok_or("测量数值超出范围")?;
            let budget = if name == grains || scale.is_none() {
                None
            } else {
                uncertainty(&self.material, &s)
            };
            let [a, b, c] = s.d10_d50_d90;
            let u = budget
                .as_ref()
                .map(|v| {
                    format!(
                        "{},{},{},{},{},{}",
                        v.u_repeat, v.u_calibration, v.u_other, v.combined, v.k, v.expanded
                    )
                })
                .unwrap_or_else(|| ",,,,,".into());
            writeln!(
                summary,
                "{name},{},{},{},{},{},{a},{b},{c},{unit},{u}",
                s.n,
                s.mean,
                s.sd.map(|x| x.to_string()).unwrap_or_default(),
                s.min,
                s.max
            )
            .unwrap();
            series.push(json!({"series":name,"stats":s,"uncertainty":budget}));
            for (i, x) in xs.iter().enumerate() {
                writeln!(table, "{name},{},{x},{unit},", i + 1).unwrap();
            }
            let axis = if name == grains {
                "Equivalent diameter (µm)".into()
            } else {
                format!("Thickness ({unit})")
            };
            figures.push((name, title, axis, xs, None));
        }
        let phase = self.phase_percent();
        if let (Some(v), Some(res)) = (phase, &self.result) {
            let t = res.stats.threshold;
            let levels = [
                t.saturating_sub(1),
                t,
                t.saturating_add(1)
                    .min(if f.bits == 8 { 255 } else { 65535 }),
            ];
            let labels = levels.map(|t| format!("T={t}")).to_vec();
            figures.push((
                "area",
                if self.material.pores {
                    "Pore area fraction"
                } else {
                    "Target area fraction"
                },
                "Area (%)".into(),
                v.to_vec(),
                Some(labels),
            ));
        }
        if self.regions.is_empty()
            && profiles.is_empty()
            && layer_html.is_empty()
            && self.grains.is_none()
            && figures.is_empty()
            && lines.is_empty()
        {
            return Err("请先分析 ROI、识别颗粒或测量材料".into());
        }
        let doc = json!({"source":self.file.as_ref().and_then(|p|p.file_name()).map(|p|p.to_string_lossy()),"version":env!("CARGO_PKG_VERSION"),"unit":unit,"um_per_px":scale,"panel":self.index,"bounds":self.bounds,"bits":f.bits,"group":self.group,"material":self.material,"series":series,"intercepts":line_stats,"records":data,"roi":self.region,"roi_exclude_annotation":self.mask,"particle_exclude_annotation":self.grain_mask,"legacy":self.legacy,"area_percent_minus_current_plus":phase,"roi_stats":self.result.as_ref().map(|r|&r.stats),"particles":self.grains.as_ref().map(|a|&a.report),"edits":self.changes});
        let dir = (1..=9999)
            .map(|i| parent.join(format!("Liji-materials-{i:03}")))
            .find(|p| !p.exists())
            .ok_or("请选择其他目录")?;
        fs::create_dir(&dir).map_err(|e| e.to_string())?;
        self.quantitative_export(&dir, &profiles)?;
        self.export_spatial(&dir, "").map_err(|e| e.to_string())?;
        if has_stack {
            fs::write(dir.join("stack.csv"), stack).map_err(|e| e.to_string())?;
            layer_html.push_str("<a href='stack.csv'>Stack / CSV</a>");
        }
        let manual = layers.lines().nth(1).is_some();
        if manual {
            fs::write(dir.join("layers.csv"), layers).map_err(|e| e.to_string())?;
        }
        self.export_masks(&dir)?;
        self.export_checks(&dir)?;
        let en = english();
        let local = lang;
        let mut html=String::from("<!doctype html><meta charset=utf-8><title>Liji · Materials</title><style>body{max-width:940px;margin:3% auto;font:16px/1.6 system-ui;color:#193347}h1{border-top:6px solid teal}img{width:100%;break-inside:avoid}a{color:teal}</style><h1>");
        html.push_str(lang("材料显微分析</h1>", "Materials microscopy</h1>"));
        liji_export::write_local!(html,en,"<p>P{} · {} bit · {}　<a href='summary.csv'>描述统计</a>　<a href='measurements.csv'>原始数值</a>　<a href='reference_checks.csv'>精度复核</a>　<a href='sections.csv'>截线</a>　<a href='materials.json'>复核参数</a></p>","<p>P{} · {} bit · {} · <a href='summary.csv'>Summary</a> · <a href='measurements.csv'>Measurements</a> · <a href='reference_checks.csv'>Reference checks</a> · <a href='sections.csv'>Transects</a> · <a href='materials.json'>Parameters</a></p>",self.index,f.bits,unit).unwrap();
        if self.grains.is_some() {
            html.push_str(local("<p><a href='foreground.png'>入选区域</a>　<a href='contours.png'>全部轮廓</a>　<a href='interfaces.png'>候选接触界</a>　候选边界需人工复核。</p>","<p><a href='foreground.png'>Foreground</a> · <a href='contours.png'>Contours</a> · <a href='interfaces.png'>Contact boundaries</a> · Review candidate boundaries manually.</p>"));
        }
        if !layer_html.is_empty() {
            if manual {
                html.push_str("<a href='layers.csv'>Layers / CSV</a>");
            }
            html.push_str(&layer_html);
        }
        if self.grains.is_some() {
            html.push_str("<p><a href='spatial.svg'>Spatial map / 空间分布</a> · <a href='spatial.csv'>Neighbors</a> · <a href='contacts.csv'>Contacts</a> · <a href='gaps.csv'>1 px gaps</a> · <a href='spatial.json'>Grades / JSON</a> · <a href='rdf.csv'>g(r) / CSV</a></p>");
        }
        html.push_str("<p><a href='regions.csv'>ROI / CSV</a> · <a href='regions.json'>ROI / JSON</a> · <a href='pores.csv'>Pores / CSV</a> · <a href='uniformity.csv'>Film CV / CSV</a></p>");
        if self.grains.is_some() {
            html.push_str("<p><a href='morphology.csv'>Morphology / CSV</a></p>");
        }
        for (index, step, values) in &profiles {
            liji_export::profile(&dir, *index, *step, unit, values).map_err(|e| e.to_string())?;
            let valid = values.iter().flatten().count();
            if let Some(st) = stats(&values.iter().copied().flatten().collect::<Vec<_>>()) {
                let [a, b, c] = st.d10_d50_d90;
                let cv = fmt(st.sd.map(|s| s / st.mean * 100.));
                write!(
                    html,
                    "<p>#{index} · SD {} {unit} · CV {cv} % · Δ {:.6} {unit}</p>",
                    fmt(st.sd),
                    st.max - st.min
                )
                .unwrap();
                writeln!(
                    summary,
                    "profile-{index:03},{},{},{},{},{},{a},{b},{c},{unit},,,,,,",
                    st.n,
                    st.mean,
                    st.sd.map(|v| v.to_string()).unwrap_or_default(),
                    st.min,
                    st.max
                )
                .unwrap();
                liji_export::write_local!(
                    html,
                    en,
                    "<p>扫描均值 {:.6} {unit} · 最小 {:.6} · 最大 {:.6}</p>",
                    "<p>Scan mean {:.6} {unit} · Minimum {:.6} · Maximum {:.6}</p>",
                    st.mean,
                    st.min,
                    st.max
                )
                .unwrap();
            }
            liji_export::write_local!(html,en,r#"<p>连续膜厚 #{index} · 有效 {valid}/{} · 步距 {step} {unit}　<a href="profile-{index:03}.csv">位置与厚度</a></p><img src="profile-{index:03}.svg" alt="Film profile">"#,r#"<p>Film profile #{index} · Valid {valid}/{} · Step {step} {unit} · <a href="profile-{index:03}.csv">Position and thickness</a></p><img src="profile-{index:03}.svg" alt="Film profile">"#,values.len()).unwrap();
        }
        if let Some(r) = &self.review {
            let s = &r.scores;
            liji_export::write_local!(html,en,r#"<p>标注对照 {:?} · Dice {} · IoU {} · P {} · R {} · F1 {}（容差 {} px）</p><img src="validation.png" alt="Pixel differences">"#,r#"<p>Reference {:?} · Dice {} · IoU {} · P {} · R {} · F1 {} (tolerance {} px)</p><img src="validation.png" alt="Pixel differences">"#,s.target,fmt(s.dice),fmt(s.iou),fmt(s.precision),fmt(s.recall),fmt(s.f1),s.tolerance_px).unwrap();
        }
        if let Some(v) = phase {
            liji_export::write_local!(
                html,
                en,
                "<p>{} {:.6}%　阈值 −1 / +1 灰度级　{:.6}% / {:.6}%</p>",
                "<p>{} {:.6}% · Threshold −1 / +1 levels · {:.6}% / {:.6}%</p>",
                if self.material.pores {
                    lang("二维孔隙面积率", "2D pore area fraction")
                } else {
                    lang("目标面积率", "Target area fraction")
                },
                v[1],
                v[0],
                v[2]
            )
            .unwrap();
        }
        for row in &series {
            let s = &row["stats"];
            let title = match row["series"].as_str() {
                Some("grains") => lang("晶粒等效圆直径", "Grain equivalent diameter"),
                Some("particles") => lang("颗粒等效圆直径", "Particle equivalent diameter"),
                Some("film") => lang("自动膜厚", "Automatic thickness"),
                _ => lang("手动膜厚", "Manual thickness"),
            };
            liji_export::write_local!(
                html,
                en,
                "<p><b>{title}</b>　n = {}　均值 {} {unit}　SD {} {unit}</p>",
                "<p><b>{title}</b> · n = {} · Mean {} {unit} · SD {} {unit}</p>",
                s["n"],
                fmt(s["mean"].as_f64()),
                fmt(s["sd"].as_f64())
            )
            .unwrap();
            let u = &row["uncertainty"];
            if !u.is_null() {
                liji_export::write_local!(html,en,"<p>合成标准不确定度 {} µm　扩展不确定度 {} µm　k = {}</p>","<p>Combined standard uncertainty {} µm · Expanded uncertainty {} µm · k = {}</p>",
                        fmt(u["combined"].as_f64()),
                        fmt(u["expanded"].as_f64()),
                        u["k"]
                    ).unwrap();
            }
        }
        if let Some(l) = line_stats {
            liji_export::write_local!(html,en,"<p>平均晶界截距 {} {unit} · 总线长 {:.6} {unit} / {} 次内部穿越</p>","<p>Mean linear intercept {} {unit} · Total length {:.6} {unit} / {} internal crossings</p>",
                    fmt(l.mean),
                    l.total_length,
                    l.crossings
                ).unwrap();
        }
        html.push_str(local("<p>等效圆直径按入选对象计数。自动膜厚以每次有效截线均值为一条记录。二维面积率不能直接推断三维孔隙率。阈值变化仅用于敏感性检查。未提供完整输入时不报告扩展不确定度。</p>","<p>Diameters count selected objects. Each valid transect contributes one mean thickness. A 2D area fraction alone cannot establish 3D porosity. Threshold variations show sensitivity only. Expanded uncertainty requires complete inputs.</p>"));
        for (name, title, axis, values, labels) in &figures {
            figure(
                &dir,
                Series {
                    name,
                    title,
                    axis,
                    values,
                    labels: labels.as_deref(),
                },
            )
            .map_err(|e| e.to_string())?;
            write!(html, "<img alt='{title}' src='{name}.svg'>").unwrap();
        }
        for (name, content) in [
            (
                "materials.json",
                serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())?,
            ),
            ("summary.csv", summary),
            ("measurements.csv", table),
            ("sections.csv", sections),
            ("report.html", html),
        ] {
            fs::write(dir.join(name), content).map_err(|e| e.to_string())?;
        }
        Ok(dir)
    }
}

impl Lab {
    fn layer_controls(&mut self, ui: &mut egui::Ui) {
        ui.horizontal(|ui| {
            if ui
                .selectable_label(self.tool == 11, t(TOOLS[11].0))
                .clicked()
            {
                self.pending.clear();
                self.tool = 11;
            }
            if ui
                .selectable_label(self.tool == 12, t(TOOLS[12].0))
                .clicked()
            {
                self.pending.clear();
                self.tool = 12;
            }
            if self.tool == 11
                && ui
                    .add_enabled(
                        self.pending.len() >= 3,
                        egui::Button::new(lang("完成 · Enter", "Finish · Enter")),
                    )
                    .clicked()
            {
                self.complete();
            }
        });
        if self.tool != 11 {
            return;
        }
        ui.small(lang("沿膜面法线依次点选首界面、内部界面和末界面。按首末点方向投影。","Pick outer, internal and final interfaces along the normal. Projection uses the first and last points."));
        let (Some(f), Ok(scale)) = (&self.frame, self.calibration()) else {
            return;
        };
        let unit = if scale.is_some() { "µm" } else { "px" };
        for (i, (q, _, _)) in self
            .records
            .iter()
            .enumerate()
            .rev()
            .filter(|(_, r)| r.0.kind == "layers")
        {
            let Ok(r) = q.read(f, scale) else { continue };
            ui.strong(bi_format!(
                "#{} · 总厚度 {:.5} {unit}",
                "#{} · Total {:.5} {unit}",
                i + 1,
                r.value
            ));
            for (j, x) in scan_values(&r, scale.unwrap_or(1.))
                .into_iter()
                .flatten()
                .enumerate()
            {
                let fraction = x / r.value;
                ui.add(egui::ProgressBar::new(fraction as f32).text(format!(
                    "L{}   {x:.5} {unit}   ·   {:.2}%",
                    j + 1,
                    100. * fraction
                )));
            }
        }
    }
}

fn stack_summary(r: &Reading, factor: f64) -> (usize, usize, Vec<f64>) {
    let layers = crate::geometry::layer_count(r).max(1);
    let mut sums = vec![0.; layers];
    let mut valid = 0;
    for row in r.sections.chunks_exact(layers) {
        if row.iter().any(Option::is_none) {
            continue;
        }
        valid += 1;
        for (sum, [a, b]) in sums.iter_mut().zip(row.iter().flatten()) {
            *sum += (a[0] - b[0]).hypot(a[1] - b[1]) * factor;
        }
    }
    for x in &mut sums {
        *x /= valid as f64;
    }
    (valid, r.sections.len() / layers, sums)
}
