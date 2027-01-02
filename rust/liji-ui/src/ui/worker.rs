use super::*;
use std::thread::{self, JoinHandle};
pub(super) struct Job(usize, JoinHandle<Result<Analysis, &'static str>>);
impl Workspace {
    pub(super) fn busy(&self) -> bool {
        !self.workers.is_empty() || !self.queue.is_empty()
    }
    pub(super) fn pump(&mut self) {
        if !self.busy() {
            return;
        }
        for j in (0..self.workers.len()).rev() {
            if !self.workers[j].1.is_finished() {
                continue;
            }
            let Job(i, h) = self.workers.swap_remove(j);
            match h.join().unwrap_or(Err("后台计算异常")) {
                Ok(a) => {
                    let v = &mut self.views[i];
                    v.grains = Some(a);
                    v.clear_review();
                    v.material.grains = false;
                    v.grain_view = true;
                    v.materials_open = false;
                    v.tool = 0;
                    v.texture = None;
                    v.original = false;
                    v.note = "批量分析完成".into();
                }
                Err(e) => self
                    .failures
                    .push(bi_format!("视野 {} · {e}", "Field {} · {e}", i + 1)),
            }
        }
        let limit = thread::available_parallelism().map_or(1, |n| n.get().clamp(1, 4));
        let mut pixels: usize = self
            .workers
            .iter()
            .filter_map(|j| self.views[j.0].frame.as_ref())
            .map(|f| f.gray.len())
            .sum();
        while self.workers.len() < limit {
            let Some(&i) = self.queue.front() else { break };
            let v = &self.views[i];
            let Some(f) = v.frame.as_ref() else {
                self.queue.pop_front();
                self.failures.push("缺少图像".into());
                continue;
            };
            // Run large fields alone to contain segmentation scratch memory.
            if !self.workers.is_empty()
                && (pixels + f.gray.len() > 6_000_000
                    || f.gray.len() > 4_000_000
                    || self
                        .workers
                        .iter()
                        .any(|j| self.views[j.0].frame.as_ref().unwrap().gray.len() > 4_000_000))
            {
                break;
            }
            self.queue.pop_front();
            if !v.changes.is_empty() {
                continue;
            }
            let (frame, settings, scale, bar, legacy, mask) = (
                f.clone(),
                v.settings,
                v.calibration(),
                v.bar,
                v.legacy,
                v.grain_mask,
            );
            match thread::Builder::new().spawn(move || {
                let m = if mask {
                    Some(bar.ok_or("缺少标尺")?.mask(&frame, legacy))
                } else {
                    None
                };
                particles::analyze(&frame, m.as_deref(), scale?.ok_or("缺少标定")?, settings)
            }) {
                Ok(h) => {
                    pixels += f.gray.len();
                    self.workers.push(Job(i, h));
                }
                Err(e) => self.failures.push(e.to_string()),
            }
        }
        self.status = if self.busy() {
            bi_format!(
                "后台计算  {}   /   排队  {}",
                "Running {}   /   Queued {}",
                self.workers.len(),
                self.queue.len()
            )
        } else if std::mem::take(&mut self.stopped) {
            "已停止，已完成的结果保留".into()
        } else {
            "批处理结束，请核对入选数量和分组".into()
        };
    }
}

pub(super) enum Output {
    Single(Box<Analysis>, bool),
    Pair(Box<[studio::Candidate; 2]>),
}
pub(super) struct Interactive {
    handle: JoinHandle<Result<Output, String>>,
    pub(super) discard: bool,
}
impl Lab {
    pub(super) fn launch(
        &mut self,
        work: impl FnOnce() -> Result<Output, String> + Send + 'static,
    ) -> Result<(), String> {
        if self.job.is_some() {
            return Err("后台计算中".into());
        }
        self.job = Some(Interactive {
            handle: thread::Builder::new()
                .spawn(work)
                .map_err(|e| e.to_string())?,
            discard: false,
        });
        Ok(())
    }
    pub(super) fn start_analysis(&mut self) -> Result<(), String> {
        self.run_detection(false)
    }
    pub(super) fn start_recommended(&mut self) -> Result<(), String> {
        self.run_detection(true)
    }
    fn run_detection(&mut self, auto: bool) -> Result<(), String> {
        if !self.changes.is_empty() || !self.picks.is_empty() {
            return Err("请先完成或撤销修正".into());
        }
        let f = self.frame.clone().ok_or("请打开图像")?;
        let scale = self.calibration()?.ok_or("请先核对并确认标定")?;
        let (s, mask, bar, legacy) = (self.settings, self.grain_mask, self.bar, self.legacy);
        self.launch(move || {
            let b = if mask {
                Some(bar.ok_or("未识别标尺")?.mask(&f, legacy))
            } else {
                None
            };
            let s = if auto {
                let best = particles::recommend(&f, b.as_deref())
                    .ok_or("Insufficient contrast / 对比度不足")?;
                Settings {
                    adaptive: s.background == 0 && best.adaptive,
                    dark: best.dark ^ (s.background != 0 && best.adaptive),
                    offset: if s.background == 0 { best.offset } else { 0 },
                    ..s
                }
            } else {
                s
            };
            let result = particles::analyze(&f, b.as_deref(), scale, s)?;
            if auto && result.report.particles.is_empty() {
                return Err("No retained particles / 请复核粒径范围".into());
            }
            Ok(Output::Single(Box::new(result), auto))
        })
    }
    pub(super) fn finish_job(&mut self) -> Result<(), String> {
        let Some(job) = self.job.take() else {
            return Ok(());
        };
        let result = job.handle.join().map_err(|_| "后台计算异常")?;
        if job.discard {
            self.note = "已取消 · 保留原结果".into();
            return Ok(());
        }
        match result? {
            Output::Single(a, auto) => {
                let before = self.grains.as_ref().map(|v| v.report.particles.len());
                let after = a.report.particles.len();
                self.settings = a.report.settings;
                self.install_analysis(*a);
                if auto {
                    let method = if self.settings.background > 0 {
                        lang("局部背景", "Local background")
                    } else if self.settings.adaptive {
                        "Gaussian"
                    } else {
                        "Otsu"
                    };
                    let polarity = if self.settings.adaptive ^ self.settings.dark {
                        lang("暗", "dark")
                    } else {
                        lang("亮", "bright")
                    };
                    let numbers =
                        before.map_or_else(|| after.to_string(), |n| format!("{n} → {after}"));
                    self.note=bi_format!("推荐 {method} · {polarity} · {numbers} 个 · 请复核漏分与过分割","{method} · {polarity} · {numbers} · Check missed particles and oversplitting");
                }
            }
            Output::Pair(pair) => self.install_pair(*pair),
        }
        Ok(())
    }
}
impl Workspace {
    pub(super) fn wait_interactive(&mut self, ctx: &egui::Context) -> bool {
        let v = &mut self.views[self.active];
        let Some(job) = &v.job else { return false };
        if job.handle.is_finished() {
            if let Err(e) = v.finish_job() {
                v.note = e;
            }
            return false;
        }
        if ctx.input(|i| i.viewport().close_requested()) {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            self.ask_close = true;
        }
        ctx.request_repaint_after(std::time::Duration::from_millis(32));
        egui::TopBottomPanel::top("progress").show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.spinner();
                ui.label(v.title());
                ui.label(t("正在分析 · 原结果保留至计算完成"));
                if ui.button(t("取消结果")).clicked() {
                    v.job.as_mut().unwrap().discard = true;
                }
                ui.add(egui::Slider::new(&mut v.zoom, 1.0..=16.0).suffix("×"));
            });
        });
        egui::CentralPanel::default()
            .frame(egui::Frame::new().fill(INK))
            .show(ctx, |ui| {
                ui.add_enabled_ui(false, |ui| v.canvas(ui));
            });
        true
    }
}
