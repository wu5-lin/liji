//! Research tables and editable, self-contained vector plots.
use super::escape;
use liji_report::study::Study;
use std::{fmt::Write, fs, io, path::Path};

fn number(v: Option<f64>) -> String {
    v.map(|x| x.to_string()).unwrap_or_default()
}
fn svg(title: &str, w: usize, h: usize) -> String {
    format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Arial, sans-serif" font-size="17" fill="#19344a"><rect width="100%" height="100%" fill="white"/><text x="36" y="38" font-size="22" font-weight="bold">{title}</text>"##
    )
}
fn distribution(g: &Study, id: usize) -> String {
    let mut s = svg(
        &format!("G{id}   /   Cumulative diameter distribution"),
        1000,
        550,
    );
    let hi = g.ordered.last().copied().unwrap_or(1.) * 1.05;
    for i in 0..=5 {
        let y = 470 - i * 76;
        let x = 90 + 172 * i;
        write!(s,r##"<path d="M90 {y}H950" stroke="#d9e2eb"/><text x="75" y="{}" text-anchor="end">{}%</text><text x="{x}" y="498" text-anchor="middle">{:.4}</text>"##,y+5,20*i,hi*i as f64/5.).unwrap();
    }
    s.push_str(r##"<text x="520" y="534" text-anchor="middle">Equivalent circular diameter (µm)</text><text x="90" y="72" fill="#126c68">Empirical CDF</text>"##);
    let n = g.ordered.len();
    let mut path = String::from("M90 470");
    let mut i = 0;
    while i < n {
        let v = g.ordered[i];
        while i < n && g.ordered[i] == v {
            i += 1;
        }
        write!(
            path,
            "H{:.4}V{:.4}",
            90. + 860. * v / hi,
            470. - 380. * i as f64 / n as f64
        )
        .unwrap();
    }
    write!(
        s,
        r##"<path d="{path}H950" stroke="#126c68" stroke-width="3" fill="none"/>"##
    )
    .unwrap();
    for (fit, log, color, dash, label, x) in [
        (&g.normal, false, "#3955b5", "10 5", "Normal", 330),
        (&g.lognormal, true, "#ba5227", "3 4", "Lognormal", 630),
    ] {
        if let Some(m) = fit {
            let mut curve = String::new();
            for j in 0..=860 {
                write!(
                    curve,
                    "{}{} {:.4}",
                    if j == 0 { "M" } else { "L" },
                    90 + j,
                    470. - 380. * m.cdf(hi * j as f64 / 860., log)
                )
                .unwrap();
            }
            write!(s,r#"<path d="{curve}" stroke="{color}" stroke-dasharray="{dash}" stroke-width="2.5" fill="none"/><text x="{x}" y="72" fill="{color}">{label}  D = {:.4}</text>"#,m.ks_distance).unwrap();
        }
    }
    s.push_str("</svg>");
    s
}
fn interval_plot(groups: &[Study], offset: usize) -> String {
    let mut s = svg(
        "Specimen means   /   95% t intervals (µm)",
        1000,
        158 + groups.len() * 74,
    );
    let mut lo = 0f64;
    let mut hi = 0f64;
    for g in groups {
        if let Some([a, b]) = g.ci95 {
            lo = lo.min(a);
            hi = hi.max(b);
        }
        for p in &g.specimens {
            if let Some(m) = &p.particles {
                hi = hi.max(m.mean);
            }
        }
    }
    if hi <= lo {
        hi = 1.;
    }
    let x = |v: f64| 185. + 740. * (v - lo) / (hi - lo);
    for tick in 0..=5 {
        let v = lo + (hi - lo) * tick as f64 / 5.;
        let t = x(v);
        write!(s,r##"<path d="M{t} 94V{}" stroke="#e1e8ed"/><text x="{t}" y="{}" text-anchor="middle">{v:.4}</text>"##,95+groups.len()*74,122+groups.len()*74).unwrap();
    }
    s.push_str(r##"<text x="36" y="72" fill="#566879">Dots: individual specimen means     Diamond: equal-weight mean     Line: 95% CI</text>"##);
    for (i, g) in groups.iter().enumerate() {
        let y = 128 + i * 74;
        write!(
            s,
            r#"<text x="36" y="{}">G{}   n={}</text>"#,
            y + 5,
            i + offset + 1,
            g.specimens.iter().filter(|p| p.particles.is_some()).count()
        )
        .unwrap();
        if let Some([a, b]) = g.ci95 {
            write!(
                s,
                r##"<path stroke="#263954" stroke-width="3" d="M{} {y}H{} M{} {}v18 M{} {}v18"/>"##,
                x(a),
                x(b),
                x(a),
                y - 9,
                x(b),
                y - 9
            )
            .unwrap();
        }
        for (j, p) in g.specimens.iter().enumerate() {
            if let Some(m) = &p.particles {
                write!(s,r##"<circle cx="{}" cy="{}" r="4.5" fill="#138580" opacity=".75"><title>{} · {:.6}</title></circle>"##,x(m.mean),y-21+j%3*6,escape(&p.id),m.mean).unwrap();
            }
        }
        if let Some(m) = &g.specimen_means {
            write!(
                s,
                r##"<path fill="#bd5525" d="M{} {y}l7 -7 7 7 -7 7Z"/>"##,
                x(m.mean) - 7.
            )
            .unwrap();
        }
    }
    s.push_str("</svg>");
    s
}
pub(super) fn export(dir: &Path, groups: &[Study], en: bool) -> io::Result<String> {
    let mut html = String::from(if en {
        "<h2>Independent specimens</h2><p>Equal weight per specimen. Blank IDs or empty specimens disable inference. The two-sided 95% t interval assumes independent, approximately normal specimen means. Distribution fits are descriptive. D is the maximum CDF difference, not a p-value.</p>"
    } else {
        "<h2>独立样品</h2><p>每个样品等权。缺少编号或存在空样品时不做组推断。双侧 95% t 区间假设样品均值独立且近似正态。颗粒分布拟合仅供描述，D 为累积分布最大差值，不是 p 值。</p>"
    });
    html.push_str(r#"<p><a href="specimens.csv">Specimens</a> · <a href="intervals.csv">95% CI</a> · <a href="fits.csv">Fits</a> · <a href="study.json">JSON</a></p>"#);
    let mut units = String::from("group_id,specimen_key,fields,particles,mean_um,sd_um,d50_um\n");
    let mut intervals=String::from("group_id,unassigned_fields,specimens,valid_specimens,mean_um,sd_um,se_um,ci95_low_um,ci95_high_um\n");
    let mut fits = String::from("group_id,n,model,location,sigma_mle,aic,ks_distance\n");
    fs::write(dir.join("study.json"), serde_json::to_vec_pretty(groups)?)?;
    for (page, chunk) in groups.chunks(10).enumerate() {
        let name = format!("intervals-{}.svg", page + 1);
        if chunk.iter().any(|g| !g.specimens.is_empty()) {
            fs::write(dir.join(&name), interval_plot(chunk, page * 10))?;
            write!(html, r#"<img src="{name}" alt="Specimen means"/>"#).unwrap();
        }
    }
    for (i, g) in groups.iter().enumerate() {
        let id = i + 1;
        let a = g.specimen_means.as_ref();
        let valid = g.specimens.iter().filter(|s| s.particles.is_some()).count();
        writeln!(
            intervals,
            "G{id},{},{},{valid},{},{},{},{},{}",
            g.unassigned_fields,
            g.specimens.len(),
            number(a.map(|s| s.mean)),
            number(a.and_then(|s| s.sd)),
            number(g.se),
            number(g.ci95.map(|x| x[0])),
            number(g.ci95.map(|x| x[1]))
        )
        .unwrap();
        write!(html, "<h3>G{id} · {}</h3>", escape(&g.group)).unwrap();
        if let Some([lo, hi]) = g.ci95 {
            write!(
                html,
                "<p>n = {valid} · Mean {:.6} µm · 95% CI [{lo:.6}, {hi:.6}] µm</p>",
                a.unwrap().mean
            )
            .unwrap();
        } else {
            html.push_str(if en {
                "<p>95% CI unavailable. Check specimen IDs and replication.</p>"
            } else {
                "<p>无 95% 区间，请检查样品编号和有效重复数。</p>"
            });
        }
        for (j, p) in g.specimens.iter().enumerate() {
            let m = p.particles.as_ref();
            writeln!(
                units,
                "G{id},S{},{},{},{},{},{}",
                j + 1,
                p.fields.len(),
                m.map_or(0, |s| s.n),
                number(m.map(|s| s.mean)),
                number(m.and_then(|s| s.sd)),
                number(m.map(|s| s.d10_d50_d90[1]))
            )
            .unwrap();
            write!(
                html,
                "<div>S{} · {} · n = {} · {} µm</div>",
                j + 1,
                escape(&p.id),
                m.map_or(0, |s| s.n),
                m.map_or_else(|| "—".into(), |s| format!("{:.6}", s.mean))
            )
            .unwrap();
        }
        for (name, fit) in [("normal", &g.normal), ("lognormal", &g.lognormal)] {
            if let Some(f) = fit {
                writeln!(
                    fits,
                    "G{id},{},{name},{},{},{},{}",
                    g.ordered.len(),
                    f.location,
                    f.sigma,
                    f.aic,
                    f.ks_distance
                )
                .unwrap();
                write!(
                    html,
                    "<p>{name} · AIC {:.3} · D {:.5}</p>",
                    f.aic, f.ks_distance
                )
                .unwrap();
            }
        }
        if !g.ordered.is_empty() {
            let name = format!("cdf-G{id}.svg");
            fs::write(dir.join(&name), distribution(g, id))?;
            write!(html, r#"<img src="{name}" alt="G{id} CDF"/>"#).unwrap();
        }
    }
    for (file, data) in [
        ("specimens.csv", units),
        ("intervals.csv", intervals),
        ("fits.csv", fits),
    ] {
        fs::write(dir.join(file), data)?;
    }
    Ok(html)
}
