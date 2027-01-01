mod figure;
use ab_glyph::{point, Font, FontArc, ScaleFont};
pub use figure::{figure, profile, Series};
use image::{Rgb, RgbImage};
use liji_report::Summary;
use std::{fmt::Write, io, path::Path};

type Color = [u8; 3];
const INK: Color = [24, 46, 69];
const TEAL: Color = [0, 113, 110];
const GREY: Color = [78, 98, 119];
const PALE: Color = [227, 236, 242];
struct Plot {
    font: FontArc,
    svg: String,
    png: RgbImage,
}
fn escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
}
impl Plot {
    fn bar(&mut self, x: u32, y: u32, w: u32, h: u32, [r, g, b]: Color) {
        writeln!(
            self.svg,
            r#"<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="rgb({r},{g},{b})"/>"#
        )
        .unwrap();
        for j in y..y + h {
            for i in x..x + w {
                self.png.put_pixel(i, j, Rgb([r, g, b]));
            }
        }
    }
    fn text(&mut self, x: u32, y: u32, size: u32, color: Color, text: &str) {
        let [r, g, b] = color;
        writeln!(
            self.svg,
            r#"<text x="{x}" y="{y}" font-size="{size}" fill="rgb({r},{g},{b})">{}</text>"#,
            escape(text)
        )
        .unwrap();
        let font = self.font.as_scaled(size as f32);
        let mut pen = x as f32;
        for ch in text.chars() {
            let mut glyph = font.scaled_glyph(ch);
            glyph.position = point(pen, y as f32);
            pen += font.h_advance(glyph.id);
            if let Some(shape) = self.font.outline_glyph(glyph) {
                let bounds = shape.px_bounds();
                shape.draw(|i, j, c| {
                    let x = (bounds.min.x + i as f32) as u32;
                    let y = (bounds.min.y + j as f32) as u32;
                    if let Some(p) = self.png.get_pixel_mut_checked(x, y) {
                        for (old, new) in p.0.iter_mut().zip(color) {
                            *old = (*old as f32 * (1. - c) + new as f32 * c).round() as u8;
                        }
                    }
                });
            }
        }
    }
}
pub trait Export {
    fn save(&self, folder: &Path) -> io::Result<()>;
}
impl Export for Summary {
    fn save(&self, folder: &Path) -> io::Result<()> {
        std::fs::write(
            folder.join("summary.json"),
            serde_json::to_vec_pretty(self)?,
        )?;
        let mut csv = String::from("group_id,fields,particles,mean_um,d10_um,d50_um,d90_um\n");
        let mut bins = String::from("group_id,lower_um,upper_um,count\n");
        for (i, g) in self.groups.iter().enumerate() {
            let id = i + 1;
            write!(csv, "G{id},{},{},", g.fields, g.count).unwrap();
            if let (Some(m), Some([l, d, h])) = (g.mean, g.quantiles) {
                writeln!(csv, "{m},{l},{d},{h}").unwrap();
            } else {
                csv.push_str(",,,\n");
            }
            for (j, n) in g.bins.iter().enumerate() {
                writeln!(
                    bins,
                    "G{id},{},{},{n}",
                    self.upper_um * j as f64 / 10.,
                    self.upper_um * (j + 1) as f64 / 10.
                )
                .unwrap();
            }
        }
        std::fs::write(folder.join("summary.csv"), csv)?;
        std::fs::write(folder.join("distribution.csv"), bins)?;
        let font = font_bytes()
            .find_map(|v| FontArc::try_from_vec(v).ok())
            .ok_or_else(|| io::Error::other("请安装 Noto Sans CJK 字体"))?;
        for (page, groups) in self.groups.chunks(6).enumerate() {
            let height = 540 + groups.len() as u32 * 410;
            let mut p = Plot {
                font: font.clone(),
                svg: format!(
                    r#"<svg xmlns="http://www.w3.org/2000/svg" width="3600" height="{height}" viewBox="0 0 3600 {height}" font-family="Microsoft YaHei, sans-serif">"#
                ),
                png: RgbImage::from_pixel(3600, height, Rgb([255; 3])),
            };
            p.bar(0, 0, 3600, height, [255; 3]);
            p.text(120, 130, 92, INK, "Particle size distribution");
            p.text(120,218,50,GREY,"Number weighted   /   Equivalent diameter (µm)   /   Fields pooled within each group");
            p.text(120, 356, 52, INK, "Sample group");
            p.text(1050, 356, 52, INK, "D10 — D50 — D90");
            p.text(2450, 356, 52, INK, "Frequency (%)");
            for (i, g) in groups.iter().enumerate() {
                let y = 395 + i as u32 * 410;
                let id = page * 6 + i + 1;
                p.bar(120, y, 3360, 3, PALE);
                p.text(
                    120,
                    y + 88,
                    if g.name.chars().count() > 11 { 43 } else { 54 },
                    INK,
                    &format!("G{id}   {}", g.name),
                );
                p.text(
                    120,
                    y + 176,
                    46,
                    GREY,
                    &format!("{} fields   /   n = {}", g.fields, g.count),
                );
                if let (Some(mean), Some([l, d, h])) = (g.mean, g.quantiles) {
                    p.text(120, y + 268, 48, TEAL, &format!("Mean  {mean:.5} µm"));
                    let x = |v: f64| 1050 + (v / self.upper_um * 1190.).round() as u32;
                    p.bar(1050, y + 147, 1190, 6, PALE);
                    p.bar(x(l), y + 141, x(h) - x(l), 18, TEAL);
                    for v in [l, h] {
                        p.bar(x(v) - 4, y + 116, 8, 68, TEAL);
                    }
                    p.bar(x(d) - 12, y + 96, 24, 108, INK);
                    p.text(
                        1050,
                        y + 273,
                        48,
                        INK,
                        &format!("{l:.5}   /   {d:.5}   /   {h:.5}"),
                    );
                    for (j, n) in g.bins.iter().enumerate() {
                        let h = (230. * *n as f64 / g.count as f64).round() as u32;
                        p.bar(2460 + j as u32 * 99, y + 280 - h, 84, h, TEAL);
                    }
                } else {
                    p.text(1050, y + 180, 50, GREY, "No retained particles");
                }
                p.bar(2450, y + 280, 1000, 3, GREY);
                p.text(2450, y + 342, 39, GREY, "0");
                p.text(3050, y + 342, 39, GREY, &format!("{:.5} µm", self.upper_um));
            }
            p.text(120,height-52,42,GREY,&format!("Common range  0 – {:.6} µm     /     10 equal bins     /     Frequency scale  0 – 100%",self.upper_um));
            p.svg.push_str("</svg>");
            std::fs::write(folder.join(format!("comparison-{}.svg", page + 1)), p.svg)?;
            p.png
                .save(folder.join(format!("comparison-{}.png", page + 1)))
                .map_err(io::Error::other)?;
        }
        Ok(())
    }
}

mod paper;
mod research;
pub use paper::report;
pub fn font_bytes() -> impl Iterator<Item = Vec<u8>> {
    let fonts =
        std::path::PathBuf::from(std::env::var_os("WINDIR").unwrap_or_default()).join("Fonts");
    [
        fonts.join("msyh.ttc"),
        fonts.join("simhei.ttf"),
        "/System/Library/Fonts/PingFang.ttc".into(),
        "/System/Library/Fonts/STHeiti Medium.ttc".into(),
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc".into(),
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc".into(),
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc".into(),
        fonts.join("segoeui.ttf"),
        "/System/Library/Fonts/Helvetica.ttc".into(),
        "/System/Library/Fonts/Supplemental/Arial.ttf".into(),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf".into(),
    ]
    .into_iter()
    .filter(|p| p.is_absolute())
    .filter_map(|p| std::fs::read(p).ok())
}

/// Keep the arguments shared between the two compile-time checked templates.
#[macro_export]
macro_rules! write_local {
 ($out:expr,$en:expr,$zh:literal,$english:literal $(,$arg:expr)* $(,)?)=>{
 if $en {write!($out,$english $(,$arg)*)}else{write!($out,$zh $(,$arg)*)}
 };
}
