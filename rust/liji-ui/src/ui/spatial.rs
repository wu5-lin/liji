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
                &serde_json::json!({"unit":"µm","mean_nearest":s.mean_distance,"median_nearest":s.median_distance,"contact_groups":s.groups,"contact_particles":s.clustered,"including_gap_groups":s.near_groups,"including_gap_particles":s.near_count,"grid_4x4_row_major":s.grid,"count":s.neighbors.len()}),
            )?,
        )
    }
}
