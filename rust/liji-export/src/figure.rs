//! Raster and editable vector figures use the same physical layout.
use super::*;
pub struct Series<'a> {
    pub name: &'a str,
    pub title: &'a str,
    pub axis: &'a str,
    pub values: &'a [f64],
    pub labels: Option<&'a [String]>,
}
pub fn figure(dir: &Path, s: Series<'_>) -> io::Result<()> {
    if s.values.is_empty()
        || s.values.iter().any(|v| !v.is_finite() || *v < 0.)
        || !s
            .name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-')
    {
        return Err(io::Error::other("无效绘图数据"));
    }
    let mut p = page()?;
    p.text(190, 170, 116, INK, s.title);
    let max = s.values.iter().copied().fold(0_f64, f64::max);
    let mut csv = String::from("lower,upper,count,frequency_percent\n");
    let (bars, top) = if let Some(labels) = s.labels {
        if labels.len() != s.values.len() || labels.len() > 6 {
            return Err(io::Error::other("类别与数据不匹配"));
        }
        csv = String::from("category,value\n");
        for (label, v) in labels.iter().zip(s.values) {
            writeln!(csv, "{label},{v}").unwrap();
        }
        (s.values.to_vec(), max.ceil().max(1.))
    } else {
        if max == 0. {
            return Err(io::Error::other("无有效尺寸"));
        }
        let mut bins = [0usize; 12];
        for v in s.values {
            bins[((v / max * 12.) as usize).min(11)] += 1;
        }
        let freq: Vec<_> = bins
            .iter()
            .map(|&n| 100. * n as f64 / s.values.len() as f64)
            .collect();
        for (i, n) in bins.iter().enumerate() {
            writeln!(
                csv,
                "{},{},{n},{}",
                max * (i as f64 / 12.),
                max * ((i + 1) as f64 / 12.),
                freq[i]
            )
            .unwrap();
        }
        let limit = (freq.iter().copied().fold(0_f64, f64::max) / 5.).ceil() * 5.;
        (freq, limit)
    };
    p.text(
        195,
        307,
        78,
        GREY,
        if s.labels.is_some() {
            s.axis
        } else {
            "Number fraction (%)"
        },
    );
    if s.labels.is_none() {
        p.text(2700, 307, 78, GREY, &format!("n = {}", s.values.len()));
    }
    for i in 0..=5 {
        let y = 1820 - i * 280;
        p.bar(420, y, 3000, 3, PALE);
        p.text(
            112,
            y + 24,
            76,
            INK,
            &format!("{:.1}", top * (i as f64 / 5.)),
        );
    }
    let step = 3000 / bars.len() as u32;
    for (i, &v) in bars.iter().enumerate() {
        let x = 420 + i as u32 * step;
        let h = (v / top * 1400.).round() as u32;
        let gap = if s.labels.is_some() { step / 6 } else { 6 };
        p.bar(
            x + gap,
            1820 - h,
            step - 2 * gap,
            h,
            if s.labels.is_some() && i != 1 {
                [79, 110, 154]
            } else {
                TEAL
            },
        );
        if let Some(labels) = s.labels {
            p.text(x + step / 2 - 145, 1950, 74, INK, &labels[i]);
            p.text(x + step / 2 - 160, 1790 - h, 72, INK, &format!("{v:.4}"));
        }
    }
    p.bar(416, 410, 6, 1416, INK);
    p.bar(416, 1820, 3010, 6, INK);
    if s.labels.is_none() {
        for i in 0..=6 {
            let x = 420 + i * 500;
            p.bar(x, 1820, 5, 26, INK);
            let v = max * (i as f64 / 6.);
            let text = if v == 0. {
                "0".into()
            } else if (0.01..1000.).contains(&v) {
                format!("{v:.3}")
            } else {
                format!("{v:.1e}")
            };
            p.text(x - 115, 1940, 73, INK, &text);
        }
        p.text(1220, 2110, 86, INK, s.axis);
    }
    p.svg.push_str("</svg>");
    std::fs::write(dir.join(format!("{}.svg", s.name)), p.svg)?;
    std::fs::write(dir.join(format!("{}-plot.csv", s.name)), csv)?;
    p.png
        .save(dir.join(format!("{}.png", s.name)))
        .map_err(io::Error::other)
}

fn page() -> io::Result<Plot> {
    let mut p=Plot{font:font_bytes().find_map(|v|FontArc::try_from_vec(v).ok()).ok_or_else(||io::Error::other("请安装绘图字体"))?,
 svg:r#"<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="110mm" viewBox="0 0 3600 2200" font-family="Arial, sans-serif">"#.into(),
 png:RgbImage::from_pixel(3600,2200,Rgb([255;3]))};
    p.bar(0, 0, 3600, 2200, [255; 3]);

    Ok(p)
}
pub fn profile(
    dir: &Path,
    index: usize,
    step: f64,
    unit: &str,
    values: &[Option<f64>],
) -> io::Result<()> {
    let mut p = page()?;
    let top = values.iter().flatten().copied().fold(0_f64, f64::max) * 1.1;
    let end = step * values.len().saturating_sub(1) as f64;
    if !(top > 0. && top.is_finite() && end > 0. && end.is_finite()) {
        return Err(io::Error::other("无效扫描范围"));
    }
    p.text(160, 155, 106, INK, "Film thickness profile");
    p.text(
        160,
        290,
        76,
        GREY,
        &format!(
            "Thickness ({unit})   /   {} of {} valid   /   gaps = unresolved",
            values.iter().flatten().count(),
            values.len()
        ),
    );
    for i in 0..=5 {
        let y = 1810 - i * 280;
        p.bar(480, y, 2840, 3, PALE);
        let label = |v: f64| {
            if v == 0. {
                "0".to_string()
            } else if (0.001..10000.).contains(&v) {
                format!("{v:.4}")
            } else {
                format!("{v:.2e}")
            }
        };
        p.text(54, y + 22, 68, INK, &label(top * (i as f64 / 5.)));
        p.text(360 + i * 568, 1935, 68, INK, &label(end * (i as f64 / 5.)));
    }
    p.bar(480, 410, 6, 1406, INK);
    p.bar(480, 1810, 2846, 6, INK);
    p.text(1220, 2110, 86, INK, &format!("Scan position ({unit})"));
    let mut prev: Option<(f64, f64)> = None;
    let mut csv = format!("position_{unit},thickness_{unit},valid\n");
    for (i, v) in values.iter().enumerate() {
        let d = step * i as f64;
        let Some(t) = v else {
            writeln!(csv, "{d},,false").unwrap();
            prev = None;
            continue;
        };
        writeln!(csv, "{d},{t},true").unwrap();
        let (x, y) = (480. + 2840. * (d / end), 1810. - 1400. * (t / top));
        if let Some((a, b)) = prev {
            writeln!(
                p.svg,
                r#"<line x1="{a}" y1="{b}" x2="{x}" y2="{y}" stroke="teal" stroke-width="7"/>"#
            )
            .unwrap();
            let n = (x - a).abs().max((y - b).abs()).ceil() as usize;
            for j in 0..=n {
                let u = j as f64 / n as f64;
                let (px, py) = ((a + (x - a) * u) as u32, (b + (y - b) * u) as u32);
                for r in py - 3..=py + 3 {
                    for c in px - 3..=px + 3 {
                        p.png.put_pixel(c, r, Rgb(TEAL));
                    }
                }
            }
        }
        p.bar(x as u32 - 6, y as u32 - 6, 12, 12, TEAL);
        prev = Some((x, y));
    }
    p.svg.push_str("</svg>");
    let stem = format!("profile-{index:03}");
    std::fs::write(dir.join(format!("{stem}.csv")), csv)?;
    std::fs::write(dir.join(format!("{stem}.svg")), p.svg)?;
    p.png
        .save(dir.join(format!("{stem}.png")))
        .map_err(io::Error::other)
}
