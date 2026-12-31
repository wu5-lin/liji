use super::*;
use sha2::{Digest, Sha256};
use std::{
    fs,
    time::{Duration, Instant},
};

#[derive(Default)]
pub(in crate::ui) struct Recovery {
    pub(in crate::ui) label: &'static str,
    pub(in crate::ui) failed: bool,
    pub(super) last: Option<Instant>,
    digest: Option<[u8; 32]>,
    prompt: Option<PathBuf>,
}
pub(super) fn side(p: &Path) -> PathBuf {
    let mut name = p.as_os_str().to_owned();
    name.push(".recovery");
    PathBuf::from(name)
}
fn folder(p: &Path) -> Result<PathBuf, String> {
    let dir = side(p);
    let marker = dir.join("liji-next-v1");
    match fs::create_dir(&dir) {
        Ok(()) => {
            fs::File::create_new(marker).map_err(|e| e.to_string())?;
        }
        Err(e)
            if e.kind() == std::io::ErrorKind::AlreadyExists
                && !dir.is_symlink()
                && marker.is_file() => {}
        Err(e) => {
            return Err(bi_format!(
                "无法创建恢复目录 · {e}",
                "Cannot create recovery folder · {e}"
            ))
        }
    }
    Ok(dir)
}
fn hash(doc: &Document) -> Result<[u8; 32], String> {
    Ok(Sha256::digest(serde_json::to_vec(doc).map_err(|e| e.to_string())?).into())
}
fn python(p: &Path) -> bool {
    p.extension()
        .is_some_and(|x| x.eq_ignore_ascii_case("liji"))
}
impl Workspace {
    pub(super) fn manual_checkpoint(&mut self, p: &Path) -> Result<(), String> {
        let (doc, frames) = self.document()?;
        let digest = hash(&doc)?;
        if p.exists() {
            store::backup(p, &folder(p)?.join("previous.lijn"))?;
        }
        store::save(p, &doc, &frames)?;
        self.recovery = Recovery {
            digest: Some(digest),
            label: "已保存",
            last: Some(Instant::now()),
            ..Default::default()
        };
        Ok(())
    }
    pub(super) fn draft_checkpoint(&mut self, p: &Path) -> Result<(), String> {
        let (doc, frames) = self.document()?;
        let digest = hash(&doc)?;
        if self.recovery.digest != Some(digest) {
            store::save(&folder(p)?.join("draft.lijn"), &doc, &frames)?;
            self.recovery.digest = Some(digest);
            self.recovery.label = "草稿已保存";
        }
        if self.recovery.failed || self.recovery.label == "待完成取点" {
            self.recovery.label = "自动保存已恢复";
        }
        self.recovery.failed = false;
        Ok(())
    }
    pub(in crate::ui) fn auto_checkpoint(&mut self, ctx: &egui::Context) {
        let Some(p) = self.project.clone() else {
            return;
        };
        if self.closing
            || self.comparison_test.is_some()
            || self.ask_close
            || self.recovery.prompt.is_some()
        {
            return;
        }
        let period = Duration::from_secs(30);
        let elapsed = self
            .recovery
            .last
            .get_or_insert_with(Instant::now)
            .elapsed();
        ctx.request_repaint_after(period.saturating_sub(elapsed).max(Duration::from_secs(2)));
        if elapsed < period || ctx.input(|i| i.pointer.any_down()) {
            return;
        }
        if self
            .views
            .iter()
            .any(|v| !v.pending.is_empty() || !v.picks.is_empty())
        {
            self.recovery.label = "待完成取点";
            return;
        }
        self.recovery.last = Some(Instant::now());
        if let Err(e) = self.draft_checkpoint(&p) {
            self.recovery.failed = true;
            self.recovery.label = "草稿失败";
            self.views[self.active].note = bi_format!(
                "自动保存失败，请另存 · {e}",
                "Autosave failed. Save a copy · {e}"
            );
        }
    }
    pub(super) fn choose_revision(&mut self, path: PathBuf) {
        if python(&path) || side(&path).is_dir() {
            self.recovery.prompt = Some(path);
        } else if let Err(e) = self.open_revision(&path, 0) {
            self.failures.push(e);
        }
    }
    pub(super) fn open_revision(&mut self, path: &Path, n: usize) -> Result<(), String> {
        if python(path) {
            *self = legacy::import_revision(path, n)?;
            return Ok(());
        }
        let source = match n {
            0 => path.to_owned(),
            1 => side(path).join("draft.lijn"),
            _ => side(path).join("previous.lijn"),
        };
        if n != 0
            && (!side(path).join("liji-next-v1").is_file()
                || side(path).is_symlink()
                || source.is_symlink())
        {
            return Err("恢复目录无效".into());
        }
        let mut next = Self::default();
        next.recover(&source)?;
        if n != 0 {
            next.project = None;
            next.views[next.active].note = "恢复副本已校验，请另存为新项目以启用自动保存".into();
        } else {
            next.recovery.digest = Some(hash(&next.document()?.0)?);
            next.recovery.label = "已打开";
        }
        *self = next;
        Ok(())
    }
    pub(super) fn revision_prompt(&mut self, ctx: &egui::Context) -> bool {
        let Some(p) = self.recovery.prompt.clone() else {
            return false;
        };
        if self.ask_close {
            self.recovery.prompt = None;
            return false;
        }
        egui::Window::new(t("选择项目版本"))
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, Vec2::ZERO)
            .show(ctx, |ui| {
                ui.label(p.file_name().unwrap_or_default().to_string_lossy());
                ui.small(t("草稿可能早于手动保存。恢复副本需另存，原项目保留。"));
                let draft = side(&p).join("draft.lijn");
                if !python(&p) && draft.is_file() {
                    let modified = |path: &Path| fs::metadata(path).ok()?.modified().ok();
                    if modified(&draft) > modified(&p) {
                        ui.colored_label(accent(), t("检测到较新的自动保存草稿"));
                    }
                }
                ui.horizontal(|ui| {
                    for (i, (name, file)) in [
                        (t("手动保存"), p.clone()),
                        (t("自动草稿"), draft),
                        (t("上一版"), side(&p).join("previous.lijn")),
                    ]
                    .into_iter()
                    .enumerate()
                    {
                        if ui
                            .add_enabled(python(&p) || file.is_file(), egui::Button::new(name))
                            .clicked()
                        {
                            self.recovery.prompt = None;
                            if let Err(e) = self.open_revision(&p, i) {
                                self.failures.push(e);
                            }
                            return;
                        }
                    }
                    if ui.button(t("取消")).clicked() {
                        self.recovery.prompt = None;
                    }
                });
            });
        true
    }
}
