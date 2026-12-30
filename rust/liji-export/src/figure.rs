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
    let mut p=Plot{font:font_bytes().find_map(|v|FontArc::try_from_vec(v).ok()).ok_or_else(||io::Error::other("请安装绘图字体"))?,
 svg:r#"<svg xmlns="http://www.w3.org/2000/svg" width="180mm" height="110mm" viewBox="0 0 3600 2200" font-family="Arial, sans-serif">"#.into(),
 png:RgbImage::from_pixel(3600,2200,Rgb([255;3]))};
    p.bar(0, 0, 3600, 2200, [255; 3]);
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
