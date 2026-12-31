use super::*;
use std::{
    fs,
    io::{self, Write},
    path::Path,
};
use zip::{write::SimpleFileOptions, ZipWriter};
pub(super) const HEADER:&str="field,um_per_px,n,d50_um,sample_sd_um,cal_u_relative,cal_k,d50_cal_u_um,offset,sensitivity,n_minus_1,d50_minus_1_um,n_plus_1,d50_plus_1_um\n";

#[derive(Default)]
pub(super) struct Inputs {
    length: String,
    unit: usize,
    pct: String,
    k: String,
}
fn number(v: Option<f64>) -> String {
    v.filter(|x| x.is_finite())
        .map(|x| x.to_string())
        .unwrap_or_default()
}
fn positive(s: &str) -> Option<f64> {
    s.trim()
        .parse::<f64>()
        .ok()
        .filter(|x| x.is_finite() && *x > 0.)
}
fn errors(value: f64, expected: f64) -> Result<[f64; 2], String> {
    let delta = value - expected;
    let percent = delta / expected * 100.;
    if expected > 0. && percent.is_finite() {
        Ok([delta, percent])
    } else {
        Err("参考尺寸或偏差超出范围".into())
    }
}
impl Lab {
    pub(super) fn forget_reference(&mut self, i: usize) {
        self.checks.reference_um = std::mem::take(&mut self.checks.reference_um)
            .into_iter()
            .filter(|(j, _)| *j != i)
            .map(|(j, x)| (j - usize::from(j > i), x))
            .collect();
    }
    pub(super) fn quality_controls(&mut self, ui: &mut egui::Ui) {
        ui.collapsing(
            RichText::new(t("精度复核   /   标定不确定度"))
                .color(accent())
                .strong(),
            |ui| {
                ui.small(t("用独立标准件验证最近一条长度。不会改变比例尺。"));
                if let Some(i) = self
                    .records
                    .iter()
                    .rposition(|(q, _, _)| q.kind == "length")
                {
                    let q = &self.records[i].0;
                    let value =
                        self.calibration().ok().flatten().and_then(|s| {
                            crate::geometry::measure("length", &q.points, Some(s)).ok()
                        });
                    ui.horizontal(|ui| {
                        ui.add(
                            egui::TextEdit::singleline(&mut self.check_input.length)
                                .desired_width(80.)
                                .hint_text(t("已知长度")),
                        );
                        for (j, name) in ["µm", "nm", "mm"].iter().enumerate() {
                            ui.selectable_value(&mut self.check_input.unit, j, *name);
                        }
                        if ui.button(t("记录")).clicked() {
                            let v = positive(&self.check_input.length)
                                .map(|x| x * [1., 0.001, 1000.][self.check_input.unit]);
                            if let Some(u) =
                                v.filter(|u| value.is_some_and(|x| errors(x, *u).is_ok()))
                            {
                                self.checks.reference_um.insert(i, u);
                                self.check_input.length.clear();
                            } else {
                                self.note = t("请先标定并输入有效的正数").into();
                            }
                        }
                    });
                    if let Some(&u) = self.checks.reference_um.get(&i) {
                        ui.label(bi_format!(
                            "第 {} 条 · 参考 {} µm",
                            "Record {} · Reference {} µm",
                            i + 1,
                            u
                        ));
                        if let Some([d, p]) = value.and_then(|x| errors(x, u).ok()) {
                            ui.label(bi_format!(
                                "偏差 {d:+.6} µm   {p:+.4}%",
                                "Error {d:+.6} µm   {p:+.4}%"
                            ));
                        }
                        if ui.button(t("移除参考值")).clicked() {
                            self.checks.reference_um.remove(&i);
                        }
                    }
                } else {
                    ui.label(t("先用长度工具测量已知尺寸"));
                }
                ui.separator();
                ui.small(t("填写证书相对不确定度与覆盖因子。标准不确定度填 k=1。"));
                ui.horizontal(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.check_input.pct)
                            .desired_width(80.)
                            .hint_text(t("百分数 %")),
                    );
                    ui.add(
                        egui::TextEdit::singleline(&mut self.check_input.k)
                            .desired_width(55.)
                            .hint_text("k"),
                    );
                    if ui.button(t("应用")).clicked() {
                        if let (Some(p), Some(k)) = (
                            positive(&self.check_input.pct),
                            positive(&self.check_input.k),
                        ) {
                            if (p / 100. / k).is_finite() && p / 100. / k > 0. {
                                self.checks.calibration = Some([p, k]);
                            }
                        } else {
                            self.note = t("百分数与 k 都须为有效正数").into();
                        }
                    }
                });
                if let Some([p, k]) = self.checks.calibration {
                    ui.label(bi_format!(
                        "证书 {p}%  ·  k={k}  ·  标准分量 {:.6}%",
                        "Certificate {p}%  ·  k={k}  ·  Standard {:.6}%",
                        p / k
                    ));
                    if ui.button(t("清除标定分量")).clicked() {
                        self.checks.calibration = None;
                    }
                }
                ui.small(t(
                    "论文图表会附带复核表。标定分量只反映固定轮廓的尺度误差。",
                ));
            },
        );
    }
    pub(super) fn quality_row(&self, id: usize) -> Result<String, String> {
        let a = self.grains.as_ref().ok_or("无颗粒结果")?;
        let r = &a.report;
        let s = r.settings;
        let n = r.particles.len();
        let d = r.d10_d50_d90_um.map(|x| x[1]);
        let u = self.checks.relative()?;
        let sd = r.mean_um.filter(|_| n > 1).map(|m| {
            (r.particles
                .iter()
                .map(|p| (p.diameter_um - m).powi(2))
                .sum::<f64>()
                / (n - 1) as f64)
                .sqrt()
        });
        let reason = if !s.sensitivity {
            "off"
        } else if s.adaptive {
            "adaptive"
        } else if !self.changes.is_empty() {
            "manual_edits"
        } else if s.offset.abs() == 255 {
            "offset_limit"
        } else {
            "otsu_offset"
        };
        let mut row = format!(
            "{id},{},{n},{},{},{},{},{},{},{reason}",
            r.scale,
            number(d),
            number(sd),
            number(u),
            number(self.checks.calibration.map(|x| x[1])),
            number(d.zip(u).map(|(x, u)| x * u)),
            s.offset
        );
        if reason == "otsu_offset" {
            let f = self.frame.as_ref().ok_or("无图像")?;
            let mask = if self.grain_mask {
                Some(self.bar.ok_or("无标尺")?.mask(f, self.legacy))
            } else {
                None
            };
            for delta in [-1, 1] {
                let other = particles::analyze(
                    f,
                    mask.as_deref(),
                    r.scale,
                    Settings {
                        offset: s.offset + delta,
                        ..s
                    },
                )?
                .report;
                row.push_str(&format!(
                    ",{},{}",
                    other.particles.len(),
                    number(other.d10_d50_d90_um.map(|x| x[1]))
                ));
            }
        } else {
            row.push_str(",,,,");
        }
        Ok(row + "\n")
    }
    pub(super) fn export_checks(&self, dir: &Path) -> Result<(), String> {
        let u = self.checks.relative()?;
        let scale = self.calibration()?;
        let mut csv=String::from("record,kind,value,unit,expected_um,error_um,error_pct,calibration_standard_component\n");
        for (i, (q, _, _)) in self.records.iter().enumerate() {
            let x = q.read(self.frame.as_ref().ok_or("无图像")?, scale)?.value;
            let expected = self.checks.reference_um.get(&i).copied();
            let delta = expected
                .filter(|_| scale.is_some())
                .map(|v| errors(x, v))
                .transpose()?;
            let (unit, power) = match q.kind.as_str() {
                "angle" => ("deg", 0.),
                "area" => (if scale.is_some() { "um2" } else { "px2" }, 2.),
                _ => (if scale.is_some() { "um" } else { "px" }, 1.),
            };
            let component = u
                .filter(|_| scale.is_some() && power > 0.)
                .map(|v| v * x.abs() * power);
            csv.push_str(&format!(
                "{},{},{x},{unit},{},{},{},{}\n",
                i + 1,
                q.kind,
                number(expected),
                number(delta.map(|v| v[0])),
                number(delta.map(|v| v[1])),
                number(component)
            ));
        }
        if let Some(area) = self.result.as_ref().and_then(|res| res.stats.area) {
            csv.push_str(&format!(
                ",roi_target_area,{area},um2,,,,{}\n",
                number(u.map(|v| area * 2. * v))
            ));
        }
        fs::write(dir.join("reference_checks.csv"), csv).map_err(|e| e.to_string())?;
        if self.grains.is_some() {
            fs::write(
                dir.join("measurement_quality.csv"),
                HEADER.to_owned() + &self.quality_row(1)?,
            )
            .map_err(|e| e.to_string())?;
            self.save_npz(&dir.join("particles.npz"))
                .map_err(|e| e.to_string())?;
        }
        Ok(())
    }
    pub(super) fn save_npz(&self, path: &Path) -> io::Result<()> {
        let a = self
            .grains
            .as_ref()
            .ok_or_else(|| io::Error::other("无颗粒结果"))?;
        let f = self.frame.as_ref().unwrap();
        let mut zip = ZipWriter::new(io::BufWriter::new(fs::File::create_new(path)?));
        let mut array = |name: &str, shape: String, data: &[u32]| -> io::Result<()> {
            zip.start_file(
                name,
                SimpleFileOptions::default().compression_method(zip::CompressionMethod::Stored),
            )?;
            let header =
                format!("{{'descr': '<i4', 'fortran_order': False, 'shape': ({shape}), }}");
            let width = (header.len() + 11).next_multiple_of(64) - 11;
            zip.write_all(b"\x93NUMPY\x01\x00")?;
            zip.write_all(&((width + 1) as u16).to_le_bytes())?;
            writeln!(zip, "{header:width$}")?;
            let mut buf = Vec::with_capacity(32768);
            for block in data.chunks(8192) {
                buf.clear();
                buf.extend(block.iter().flat_map(|x| x.to_le_bytes()));
                zip.write_all(&buf)?;
            }
            Ok(())
        };
        array("labels.npy", format!("{}, {}", f.h, f.w), &a.labels)?;
        let ids: Vec<_> = a
            .report
            .particles
            .iter()
            .map(|p| (p.mask_index + 1) as u32)
            .collect();
        array("keep_ids.npy", format!("{},", ids.len()), &ids)?;
        zip.finish()?.flush()
    }
}
#[test]
fn signed_error() {
    assert_eq!(errors(9., 10.).unwrap(), [-1., -10.]);
    assert!(errors(1., 0.).is_err());
}
