use super::*;

pub(super) fn controls(ui: &mut egui::Ui, s: &mut Settings) {
    let was_local = s.adaptive;
    let mut mode = if s.background > 0 {
        2
    } else {
        usize::from(s.adaptive)
    };
    ui.horizontal(|ui| {
        ui.selectable_value(&mut mode, 0, lang("全局", "Global"));
        ui.selectable_value(&mut mode, 1, lang("局部 · 8 位", "Local · 8 bit"));
        ui.selectable_value(&mut mode, 2, lang("背景校正", "Leveling"));
    });
    s.adaptive = mode == 1;
    if was_local != s.adaptive {
        s.dark = !s.dark;
    }
    if mode == 2 {
        if s.background == 0 {
            s.background = 24;
            s.offset = 0;
        }
        ui.horizontal(|ui| {
            ui.label(lang("背景半径", "Radius"));
            ui.add(
                egui::Slider::new(&mut s.background, 4..=512)
                    .logarithmic(true)
                    .suffix(" px"),
            );
        });
        ui.small(lang("半径宜大于目标半径，小于照明变化尺度。正偏移只保留更强对比。","Use a radius above particle radius and below illumination scale. Positive offsets require stronger contrast."));
    } else {
        s.background = 0;
    }
    ui.horizontal(|ui| {
        if s.adaptive {
            ui.checkbox(&mut s.dark, t("反相（亮颗粒）"));
        } else {
            ui.label(t("阈值偏移"))
                .on_hover_text(t("按原始位深的灰度单位调整"));
            ui.add(egui::DragValue::new(&mut s.offset).range(-255..=255));
            ui.checkbox(&mut s.dark, t("暗色颗粒"));
        }
    });
    ui.horizontal(|ui| {
        ui.checkbox(&mut s.split, t("拆分粘连"));
        ui.checkbox(&mut s.drop_border, t("排除触边"));
    });
    if s.split {
        let mut method = if s.conservative {
            2
        } else {
            usize::from(s.geodesic)
        };
        ui.horizontal(|ui| {
            ui.selectable_value(&mut method, 0, lang("分水岭", "Watershed"));
            ui.selectable_value(&mut method, 1, lang("晶界增强", "Geodesic"));
            ui.selectable_value(&mut method, 2, lang("抑制过分割", "Guarded"));
        });
        s.geodesic = method > 0;
        s.conservative = method == 2;
    } else {
        s.geodesic = false;
        s.conservative = false;
    }
    if s.conservative {
        ui.small(lang(
            "合并宽连接、弱灰度差的区域。低对比晶界可能误合并，请核对原图。",
            "Merges broad, weak seams. Check low-contrast interfaces for false merges.",
        ));
    }
    if s.geodesic {
        ui.horizontal(|ui| {
            ui.colored_label(warn(), t("橙色 · 候选接触界"));
            ui.colored_label(accent(), t("青色 · 外缘"));
        });
    }
    ui.checkbox(
        &mut s.sensitivity,
        lang(
            "导出阈值 ±1 对照（非高斯）",
            "Export ±1 check (non-Gaussian)",
        ),
    );
}
