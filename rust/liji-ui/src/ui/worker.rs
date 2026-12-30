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
                Err(e) => self.failures.push(format!("视野 {} · {e}", i + 1)),
            }
        }
        let limit = thread::available_parallelism().map_or(1, |n| n.get().clamp(1, 3));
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
                && (f.gray.len() > 4_000_000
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
                Ok(h) => self.workers.push(Job(i, h)),
                Err(e) => self.failures.push(e.to_string()),
            }
        }
        self.status = if self.busy() {
            format!(
                "后台计算  {}   /   排队  {}",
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
