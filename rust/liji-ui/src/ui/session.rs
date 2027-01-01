use super::*;
use liji_project::{self as store, Document, Edit, Field, Source};
use std::path::Path;
mod recovery;
pub(super) use recovery::Recovery;

impl Lab {
    fn fingerprint(&self) -> Result<u32, String> {
        let scale = self.calibration()?;
        let readings = self
            .records
            .iter()
            .map(|(q, _, _)| q.read(self.frame.as_ref().unwrap(), scale))
            .collect::<Result<Vec<_>, _>>()?;
        let details = (
            self.grains.as_ref().map(|a| &a.report),
            self.result.as_ref().map(|r| &r.stats),
            readings,
        );
        store::fingerprint(
            self.grains.as_ref().map_or(&[], |a| a.labels.as_slice()),
            self.result
                .as_ref()
                .map(|r| (r.valid.as_slice(), r.target.as_slice())),
            &details,
        )
    }
    fn snapshot(&self) -> Result<Field, String> {
        if !self.pending.is_empty() || !self.picks.is_empty() {
            return Err(bi_format!(
                "{} 尚未完成取点，请先完成或取消",
                "{} has unfinished points",
                self.title()
            ));
        }
        Ok(Field {
            tool: self.tool,
            materials_open: self.materials_open,
            checks: self.checks.clone(),
            roi_history: self.roi_history.clone(),
            annotations: self.studio.pack(),
            material: self.material.clone(),
            bounds: self.bounds,
            index: self.index,
            group: self.group.clone(),
            specimen: self.specimen.clone(),
            included: self.included,
            scale: self.calibration()?,
            bar_um: self.applied,
            legacy: self.legacy,
            detected: self.bar.is_some(),
            show_bar: self.show_bar,
            region: self.region.clone(),
            regions: self.regions.clone(),
            auto: self.auto,
            level: self.level.clone(),
            mask: self.mask,
            roi_ready: self.result.is_some(),
            settings: self.settings,
            grain_mask: self.grain_mask,
            grain_view: self.grain_view,
            analyzed: self.grains.is_some(),
            records: self.records.iter().map(|(q, _, _)| q.clone()).collect(),
            edits: self
                .changes
                .iter()
                .map(|c| Edit {
                    tool: c.tool,
                    points: c.points.clone(),
                })
                .collect(),
            fingerprint: self.fingerprint()?,
            count: self.count,
            spacing: self.spacing,
            zoom: self.zoom,
            original: self.original,
        })
    }
    fn restore(file: PathBuf, f: Frame, state: Field) -> Result<Self, String> {
        let mut v = Self::view(file, f, state.bounds, state.index, state.detected);
        if v.bar.is_none()
            && (state.detected || state.mask || state.grain_mask || state.bar_um.is_some())
        {
            return Err("标尺未能复现".into());
        }

        let f = v.frame.as_ref().unwrap();
        v.studio.unpack(state.annotations, f.w * f.h)?;
        v.checks = state.checks;
        v.roi_history = state.roi_history;
        v.legacy = state.legacy;
        if let Some(um) = state.bar_um {
            v.apply_bar(um)?;
            v.length = um.to_string();
            if v.calibration()? != state.scale {
                return Err("自动标定结果与存档不符".into());
            }
        } else if let Some(s) = state.scale {
            v.scale = s.to_string();
        }
        v.group = state.group;
        v.specimen = state.specimen;
        v.included = state.included;
        v.show_bar = state.show_bar;
        v.settings = state.settings;
        v.grain_mask = state.grain_mask;
        v.grain_view = state.grain_view;
        if state.tool >= TOOLS.len() {
            return Err("项目测量工具无效".into());
        }
        v.tool = state.tool;
        v.materials_open = state.materials_open;
        v.mask = state.mask;
        v.auto = state.auto;
        v.level = state.level;
        v.region = state.region;
        v.regions = state.regions;
        v.count = state.count;
        v.spacing = state.spacing;
        v.zoom = state.zoom;
        if state.roi_ready {
            v.analyze()?;
        }
        for q in state.records {
            let reading = q.read(v.frame.as_ref().unwrap(), state.scale)?;
            v.records.push((q, reading, state.scale));
        }
        if state.analyzed {
            v.measure_grains()?;
            let f = v.frame.as_ref().unwrap();
            let mask = if v.grain_mask {
                v.bar.map(|b| b.mask(f, v.legacy))
            } else {
                None
            };
            let a = v.grains.as_mut().unwrap();
            for e in state.edits {
                v.changes
                    .push(revise::apply(f, a, e.tool, &e.points, mask.as_deref())?);
            }
        }
        if v.fingerprint()? != state.fingerprint {
            return Err(bi_format!(
                "{} 的复算结果与存档不符",
                "{} results differ from archive",
                v.title()
            ));
        }
        v.original = state.original;
        v.note = "项目已恢复 · 结果校验通过".into();
        v.material = state.material;
        Ok(v)
    }
}
impl Workspace {
    pub(super) fn save_project(&self, path: &Path) -> Result<(), String> {
        let (doc, frames) = self.document()?;
        store::save(path, &doc, &frames)
    }
    pub(super) fn validate_import(&self) -> Result<(), String> {
        self.document()?.0.validate()
    }
    fn document(&self) -> Result<(Document, Vec<&Frame>), String> {
        if self.busy() {
            return Err("请先结束批处理".into());
        }
        let mut frames = vec![];
        let mut sources: Vec<Source> = vec![];
        for v in &self.views {
            if v.index == 0 {
                let name = v
                    .file
                    .as_ref()
                    .and_then(|p| p.file_name())
                    .ok_or("请先添加图像")?
                    .to_string_lossy()
                    .into_owned();
                frames.push(v.frame.as_deref().ok_or("缺少原图")?);
                sources.push(Source {
                    name,
                    fields: vec![],
                });
            }
            sources
                .last_mut()
                .ok_or("缺少原图")?
                .fields
                .push(v.snapshot()?);
        }
        Ok((
            Document {
                version: env!("CARGO_PKG_VERSION").into(),
                active: self.active,
                compare: self.compare,
                sources,
            },
            frames,
        ))
    }
    pub(super) fn recover(&mut self, path: &Path) -> Result<(), String> {
        if path
            .extension()
            .is_some_and(|x| x.eq_ignore_ascii_case("liji"))
        {
            *self = legacy::import(path)?;
            return Ok(());
        }
        let (doc, frames) = store::load(path)?;
        let mut views = vec![];
        for (i, (src, frame)) in doc.sources.into_iter().zip(frames).enumerate() {
            // Virtual names distinguish same-named inputs without reading stored paths.
            let file = PathBuf::from(format!("embedded-{i}")).join(src.name);
            let mut fields = src.fields.into_iter();
            let full = Lab::restore(file.clone(), frame, fields.next().ok_or("缺少原图")?)?;
            let first = views.len();
            views.push(full);
            for snapshot in fields {
                let f = views[first].frame.as_ref().unwrap().crop(snapshot.bounds);
                views.push(Lab::restore(file.clone(), f, snapshot)?);
            }
        }
        *self = Self {
            views,
            active: doc.active,
            compare: doc.compare,
            project: Some(path.to_owned()),
            status: "项目已恢复 · 结果校验通过".into(),
            ..Default::default()
        };
        Ok(())
    }
    fn apply_template(&mut self, s: Settings, batch: bool) -> Result<usize, String> {
        let selected = |i: usize, v: &Lab| if batch { v.included } else { i == self.active };
        let mut n = 0;
        for (i, v) in self.views.iter().enumerate() {
            if !selected(i, v) {
                continue;
            }
            if v.frame.as_ref().is_none_or(|f| !matches!(f.bits, 8 | 16)) {
                return Err("模板需要已打开的 8 或 16 位图像".into());
            }
            if !v.changes.is_empty() || !v.picks.is_empty() || !v.pending.is_empty() {
                return Err("选中视野有手动修正或待处理取点，未应用模板".into());
            }
            n += 1;
        }
        if n == 0 {
            return Err("请先勾选视野".into());
        }
        for (i, v) in self.views.iter_mut().enumerate() {
            if !selected(i, v) {
                continue;
            }
            if v.settings != s {
                v.settings = s;
                v.grains = None;
                v.clear_review();
                v.material.grains = false;
            }
            v.texture = None;
            v.grain_view = true;
            v.materials_open = false;
            v.tool = 0;
            v.original = false;
        }
        Ok(n)
    }
    fn notify(&mut self, result: Result<String, String>) {
        match result {
            Ok(message) => {
                self.views[self.active].note = message.clone();
                self.status = message;
            }
            Err(e) => self.failures.push(e),
        }
    }
    pub(super) fn request_open(&mut self, path: PathBuf) {
        if self.views[0].frame.is_some() {
            self.pending_open = Some(path);
        } else {
            self.choose_revision(path);
        }
    }
    fn save_dialog(&mut self, as_new: bool) -> bool {
        let destination = if !as_new { self.project.clone() } else { None }.or_else(|| {
            rfd::FileDialog::new()
                .add_filter(t("Liji Next 项目"), &["lijn"])
                .set_file_name("analysis.lijn")
                .save_file()
        });
        let Some(path) = destination else {
            return false;
        };
        if self.pending_open.as_ref() == Some(&path) {
            self.failures
                .push(t("目标是即将打开的项目，请另存为其他名称").into());
            return false;
        }
        match self.manual_checkpoint(&path) {
            Ok(()) => {
                self.notify(Ok(bi_format!(
                    "已保存项目 · {}",
                    "Project saved · {}",
                    path.display()
                )));
                self.project = Some(path);
                true
            }
            Err(e) => {
                self.failures.push(e);
                false
            }
        }
    }
    pub(super) fn project_controls(&mut self, ui: &mut egui::Ui) {
        if ui.button(t("打开项目")).clicked() {
            if let Some(path) = rfd::FileDialog::new()
                .add_filter(t("Liji 项目 · Next / Python"), &["lijn", "liji"])
                .pick_file()
            {
                self.request_open(path);
            }
        }
        if ui
            .button(t("保存项目"))
            .on_hover_text(t("Ctrl+S · 包含图像像素，请勿公开分享"))
            .clicked()
        {
            self.save_dialog(false);
        }
        if ui.button(t("另存为")).clicked() {
            self.save_dialog(true);
        }
        ui.menu_button(t("参数模板"), |ui| {
            ui.label(t("只包含颗粒分割参数，不含标定与图片"));
            if ui.button(t("保存当前参数…")).clicked() {
                ui.close_menu();
                if let Some(path) = rfd::FileDialog::new()
                    .set_file_name("particles.lijit")
                    .add_filter(t("Liji 参数模板"), &["lijit"])
                    .save_file()
                {
                    self.notify(
                        store::write_template(&path, self.views[self.active].settings)
                            .map(|_| t("已保存模板").into()),
                    );
                }
            }
            for (batch, title) in [(false, t("应用到当前视野…")), (true, t("应用到勾选视野…"))]
            {
                if ui.button(title).clicked() {
                    ui.close_menu();
                    if let Some(path) = rfd::FileDialog::new()
                        .add_filter(t("Liji 参数模板"), &["lijit"])
                        .pick_file()
                    {
                        let result =
                            store::read_template(&path).and_then(|s| self.apply_template(s, batch));
                        self.notify(result.map(|n| {
                            bi_format!(
                                "已应用到 {n} 个视野 · 参数变化后请重新识别",
                                "Applied to {n} fields. Rerun segmentation."
                            )
                        }));
                    }
                }
            }
        });
    }
    pub(super) fn project_prompt(&mut self, ctx: &egui::Context) {
        if self.revision_prompt(ctx) {
            return;
        }
        if self.ask_close {
            egui::Window::new(t("退出 Liji Next"))
                .collapsible(false)
                .resizable(false)
                .anchor(egui::Align2::CENTER_CENTER, Vec2::ZERO)
                .show(ctx, |ui| {
                    ui.label(t("退出前是否保存当前项目？项目文件包含图像像素。"));
                    ui.horizontal(|ui| {
                        let save = ui.button(t("保存并退出")).clicked();
                        let discard = ui.button(t("直接退出")).clicked();
                        if save || discard {
                            self.ask_close = false;
                            if discard || self.save_dialog(false) {
                                self.closing = true;
                                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                            }
                        }
                        if ui.button(t("取消")).clicked() {
                            self.ask_close = false;
                        }
                    });
                });
            return;
        }
        if self.pending_open.is_none()
            && ctx.input(|i| i.modifiers.command && i.key_pressed(egui::Key::S))
        {
            self.save_dialog(false);
        }
        let Some(path) = self.pending_open.clone() else {
            return;
        };
        egui::Window::new(t("切换项目"))
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, Vec2::ZERO)
            .show(ctx, |ui| {
                ui.label(t("打开项目将替换当前工作区，未保存的修改将丢失。"));
                ui.horizontal(|ui| {
                    if (ui.button(t("先保存再打开")).clicked()
                        && self.save_dialog(self.project.as_ref() == self.pending_open.as_ref()))
                        || ui.button(t("不保存并打开")).clicked()
                    {
                        self.pending_open = None;
                        self.choose_revision(path.clone());
                    }
                    if ui.button(t("取消")).clicked() {
                        self.pending_open = None;
                    }
                });
            });
    }
}

#[cfg(test)]
mod tests;
