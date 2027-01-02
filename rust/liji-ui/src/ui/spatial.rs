use super::*;
use std::{fmt::Write, fs, io, path::Path};
fn center([x, y]: Point) -> Point {
    [x + 0.5, y + 0.5]
}
pub(super) fn links(a: &Analysis, mut draw: impl FnMut(Point, Point, bool)) {
    let ps = &a.report.particles;
    let get = |id| {
        ps.binary_search_by_key(&id, |p| p.mask_index + 1)
            .ok()
            .map(|i| center(ps[i].center_xy))
    };
    let s = a.spatial();
    for (i, j, gap) in s
        .edges
        .iter()
        .map(|&(i, j, _)| (i, j, false))
        .chain(s.gaps.iter().map(|&(i, j)| (i, j, true)))
    {
        if let (Some(x), Some(y)) = (get(i), get(j)) {
            draw(x, y, gap);
        }
    }
}
impl Lab {
    pub(super) fn spatial_controls(&mut self, ui: &mut egui::Ui) {
        let Some(a) = &self.grains else { return };
        egui::CollapsingHeader::new(lang(
            "空间分布与团聚候选",
            "Spatial distribution & contact groups",
        ))
        .default_open(true)
        .show(ui, |ui| {
            Self::spatial_summary(ui, a, &mut self.contact_overlay);
        });
    }
    fn spatial_summary(ui: &mut egui::Ui, a: &Analysis, overlay: &mut bool) {
        let s = a.spatial();
        let n = s.neighbors.len();
        if n == 0 {
            ui.label(lang("没有保留颗粒", "No retained particles"));
            return;
        }
        ui.small(lang(
            "全视野 · 4 × 4 质心计数",
            "Full field · 4 × 4 centroid counts",
        ));
        let max = *s.grid.iter().max().unwrap() as f32;
        for row in s.grid.chunks(4) {
            ui.horizontal(|ui| {
                let w = (ui.available_width() - 3. * ui.spacing().item_spacing.x) / 4.;
                for &v in row {
                    let (rect, _) = ui.allocate_exact_size(Vec2::new(w, 24.), egui::Sense::hover());
                    let f = v as f32 / max;
                    ui.painter().rect_filled(
                        rect,
                        4.,
                        Color32::from_rgb(
                            (220. - 214. * f) as u8,
                            (241. - 132. * f) as u8,
                            (239. - 134. * f) as u8,
                        ),
                    );
                    ui.painter().text(
                        rect.center(),
                        egui::Align2::CENTER_CENTER,
                        v,
                        egui::FontId::monospace(12.),
                        if f > 0.65 { Color32::WHITE } else { INK },
                    );
                }
            });
        }
        if let (Some(m), Some(d)) = (s.mean_distance, s.median_distance) {
            ui.label(bi_format!(
                "最近邻均值 / 中位数  {m:.4} / {d:.4} µm",
                "Nearest mean / median  {m:.4} / {d:.4} µm"
            ));
        }
        let g = s.groups;
        let c = s.clustered;
        let pct = c as f64 * 100. / n as f64;
        ui.strong(bi_format!(
            "{g} 个接触群 · {c}/{n} 颗粒 ({pct:.1}%)",
            "{g} contact groups · {c}/{n} ({pct:.1}%)"
        ));
        ui.label(bi_format!(
            "含 1 px 间隔 · {} 群 · {}/{}",
            "Including 1 px gaps · {} groups · {}/{}",
            s.near_groups,
            s.near_count,
            n
        ));
        let (strict, near, review, small, border) = assessment(a);
        ui.label(bi_format!(
            "团聚候选 · 直接 {strict} / 含间隙 {near}",
            "Grouping · direct {strict} / with gaps {near}"
        ));
        ui.small(lang(
            "A <25% · B 25–<60% · C ≥60% · 经验分级",
            "A <25% · B 25–<60% · C ≥60% · heuristic",
        ));
        ui.strong(lang("测量可信度检查", "Measurement reliability"));
        ui.label(match review {
            "limited" => lang("样本少于 30，证据有限", "Limited evidence · fewer than 30"),
            "review" => lang(
                "需复核分辨率、边界或间隔敏感性",
                "Review resolution, borders or gap sensitivity",
            ),
            _ => lang(
                "基础检查通过，仍需核对标尺与分割",
                "Basic checks passed. Verify scale and masks.",
            ),
        });
        ui.small(bi_format!(
            "小于 5 px² · {small}　触边 · {border}",
            "Below 5 px² · {small}   Border · {border}"
        ));
        ui.collapsing(
            lang("径向分布函数 g(r)", "Radial distribution g(r)"),
            |ui| {
                if s.rdf.is_empty() {
                    ui.label(lang("仅适用 2–6000 个颗粒", "Requires 2–6000 particles"));
                    return;
                }
                let peak = s.rdf.iter().map(|v| v.3).fold(1., f64::max);
                let (rect, _) = ui.allocate_exact_size(
                    Vec2::new(ui.available_width(), 86.),
                    egui::Sense::hover(),
                );
                let y = |g: f64| rect.bottom() - rect.height() * (g / peak) as f32;
                let w = rect.width() / 20.;
                for (i, &(lo, hi, n, g)) in s.rdf.iter().enumerate() {
                    let x = rect.left() + i as f32 * w;
                    let bar = egui::Rect::from_min_max(
                        egui::pos2(x, y(g)),
                        egui::pos2(x + w - 1., rect.bottom()),
                    );
                    ui.painter().rect_filled(bar, 1., accent());
                    ui.interact(
                        egui::Rect::from_min_size(
                            egui::pos2(x, rect.top()),
                            Vec2::new(w, rect.height()),
                        ),
                        ui.id().with(i),
                        egui::Sense::hover(),
                    )
                    .on_hover_text(format!("{lo:.4}–{hi:.4} µm · g={g:.3} · n={n}"));
                }
                ui.painter().line_segment(
                    [
                        egui::pos2(rect.left(), y(1.)),
                        egui::pos2(rect.right(), y(1.)),
                    ],
                    Stroke::new(1_f32, GOLD),
                );
                ui.small(format!(
                    "0 – {:.4} µm   ·   max {peak:.2}   ·   ─ g=1",
                    s.rdf[19].1
                ));
                ui.small(lang(
                    "矩形视野平移校正。排除标注或触边可能引入偏差。",
                    "Rectangular translation correction. Masking and border filters may bias g(r).",
                ));
            },
        );
        ui.checkbox(
            overlay,
            lang("连线 · 金色接触 / 蓝色间隔", "Gold: contact / blue: gap"),
        );
        ui.small(lang("按水平或垂直像素边判断。请复核分割与视野边缘，接触不代表物理团聚。","Axial pixel edges only. Check segmentation and field edges. Contact does not prove agglomeration."));
    }
    pub(super) fn export_spatial(&self, dir: &Path, prefix: &str) -> io::Result<()> {
        let (Some(a), Some(f)) = (&self.grains, &self.frame) else {
            return Ok(());
        };
        let s = a.spatial();
        let path = |name: &str| dir.join(format!("{prefix}{name}"));
        let mut rows=String::from("mask_index,centroid_x_px,centroid_y_px,nearest_index,nearest_um,component,group_size,near_component,near_size\n");
        let (strict, near, review, small, border) = assessment(a);
        let mut rdf = String::from("lower_um,upper_um,pairs,g_r\n");
        for (lo, hi, n, g) in &s.rdf {
            writeln!(rdf, "{lo},{hi},{n},{g}").unwrap();
        }
        fs::write(path("rdf.csv"), rdf)?;
        let mut contacts = String::from("a,b,shared_um\n");
        let mut svg=format!("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {} {}'><title>Centroids · orange = shared edge · blue = 1 px gap · teal = isolated</title><rect width='100%' height='100%' fill='#f3f8f9'/>",f.w,f.h);
        for &(i, j, v) in &s.edges {
            writeln!(contacts, "{},{},{v}", i - 1, j - 1).unwrap();
        }
        let mut gaps = String::from("a,b,gap_px\n");
        for &(i, j) in &s.gaps {
            writeln!(gaps, "{},{},1", i - 1, j - 1).unwrap();
        }
        fs::write(path("gaps.csv"), gaps)?;
        links(a, |[x, y], [u, v], gap| {
            let stroke = if gap { "#1f75bc" } else { "#c46b16" };
            writeln!(svg, "<path stroke='{stroke}' d='M{x} {y} L{u} {v}'/>").unwrap()
        });
        for (i, (p, r)) in a.report.particles.iter().zip(&s.neighbors).enumerate() {
            let [x, y] = p.center_xy;
            writeln!(
                rows,
                "{},{x},{y},{},{},{},{},{},{}",
                p.mask_index,
                r.nearest.map(|v| (v - 1).to_string()).unwrap_or_default(),
                r.distance.map(|v| v.to_string()).unwrap_or_default(),
                s.roots[i] - 1,
                s.sizes[i],
                s.near_roots[i] - 1,
                s.near_sizes[i]
            )
            .unwrap();
            let [x, y] = center(p.center_xy);
            let color = if s.sizes[i] > 1 {
                "#b0520a"
            } else if s.near_sizes[i] > 1 {
                "#1f75bc"
            } else {
                "#00756b"
            };
            writeln!(svg,"<circle cx='{x}' cy='{y}' r='2' fill='{color}'><title>mask_index {}</title></circle>",p.mask_index).unwrap();
        }
        svg.push_str("</svg>");
        fs::write(path("spatial.csv"), rows)?;
        fs::write(path("contacts.csv"), contacts)?;
        fs::write(path("spatial.svg"), svg)?;
        fs::write(
            path("spatial.json"),
            serde_json::to_vec_pretty(
                &serde_json::json!({"strict_grade":strict,"inclusive_grade":near,"review":review,"small_px":small,"border":border,"unit":"µm","mean_nearest":s.mean_distance,"median_nearest":s.median_distance,"contact_groups":s.groups,"contact_particles":s.clustered,"including_gap_groups":s.near_groups,"including_gap_particles":s.near_count,"grid_4x4_row_major":s.grid,"count":s.neighbors.len()}),
            )?,
        )
    }
}

fn assessment(a: &Analysis) -> (&'static str, &'static str, &'static str, usize, usize) {
    let s = a.spatial();
    let ps = &a.report.particles;
    let n = ps.len();
    let small = ps.iter().filter(|p| p.area_px < 5).count();
    let border = ps.iter().filter(|p| p.touches_border).count();
    let grade = |k: usize| {
        if n == 0 {
            "—"
        } else if 4 * k < n {
            "A"
        } else if 5 * k < 3 * n {
            "B"
        } else {
            "C"
        }
    };
    let review = if n < 30 {
        "limited"
    } else if small * 10 >= n || border * 10 >= n || (s.near_count - s.clustered) * 5 >= n {
        "review"
    } else {
        "basic"
    };
    (
        grade(s.clustered),
        grade(s.near_count),
        review,
        small,
        border,
    )
}
