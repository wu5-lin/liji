//! Offline evaluation of a local EMPS test split. No physical scale is inferred.
use liji_core::Frame;
use liji_particle::{particles, spatial};
use std::{collections::BTreeMap, fs, path::PathBuf};
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let dir = PathBuf::from(std::env::args_os().nth(1).ok_or("EMPS directory")?);
    for id in fs::read_to_string(dir.join("test.csv"))?.lines() {
        if id.len() != 10 || !id.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("invalid image ID".into());
        }
        let f = Frame::load(&dir.join("images").join(format!("{id}.png")))?;
        let mask = image::open(dir.join("segmaps").join(format!("{id}.png")))?;
        let img = mask.as_luma16().ok_or("expected 16-bit instance labels")?;
        assert_eq!(img.dimensions(), (f.w as u32, f.h as u32));
        let labels: Vec<_> = img.as_raw().iter().map(|&v| u32::from(v)).collect();
        let mut totals = BTreeMap::new();
        for (i, &v) in labels.iter().enumerate().filter(|(_, v)| **v != 0) {
            let t = totals.entry(v).or_insert([0usize; 3]);
            t[0] += i % f.w;
            t[1] += i / f.w;
            t[2] += 1;
        }
        let points: Vec<_> = totals
            .iter()
            .map(|(&v, &[x, y, n])| (v as usize, [x as f64 / n as f64, y as f64 / n as f64]))
            .collect();
        let result = spatial::analyze(f.w, &labels, &points, 1.);
        let mut scores = vec![];
        let choice = particles::recommend(&f, None);
        let mut diagnostics = Vec::new();
        for mode in 0..6 {
            let mut settings = particles::Settings {
                min_um: 0.,
                max_um: 2. * f.w.max(f.h) as f64,
                drop_border: false,
                dark: if mode >= 2 {
                    choice.is_some_and(|c| c.dark)
                } else {
                    mode == 1
                },
                adaptive: (2..=4).contains(&mode) && choice.is_some_and(|c| c.adaptive),
                offset: if mode >= 2 {
                    choice.map_or(0, |c| c.offset)
                } else {
                    0
                },
                geodesic: mode == 3 || mode == 4,
                conservative: mode == 4,
                background: if mode == 5 { 24 } else { 0 },
                ..Default::default()
            };
            if mode == 5 {
                settings.offset = 0;
                settings.dark ^= choice.is_some_and(|c| c.adaptive);
            }
            let a = particles::analyze(&f, None, 1., settings)?;
            let mut kept = vec![false; 1 + a.labels.iter().copied().max().unwrap_or(0) as usize];
            for p in &a.report.particles {
                kept[p.mask_index + 1] = true;
            }
            let mut overlap = 0;
            let mut denom = 0;
            for (&p, &r) in a.labels.iter().zip(&labels) {
                let fg = kept[p as usize];
                overlap += usize::from(fg && r != 0);
                denom += usize::from(fg) + usize::from(r != 0);
            }
            if mode >= 2 {
                let mut hits = BTreeMap::<(u32, u32), usize>::new();
                for (&pred, &gt) in a.labels.iter().zip(&labels) {
                    if gt != 0 && kept[pred as usize] {
                        *hits.entry((gt, pred)).or_default() += 1;
                    }
                }
                let areas: BTreeMap<_, _> = a
                    .report
                    .particles
                    .iter()
                    .map(|p| ((p.mask_index + 1) as u32, p.area_px))
                    .collect();
                let mut matched = 0usize;
                let mut by_ref = BTreeMap::<u32, usize>::new();
                let mut by_pred = BTreeMap::<u32, usize>::new();
                for ((gt, pred), area) in hits {
                    if 3 * area > totals[&gt][2] + areas[&pred] {
                        matched += 1;
                    }
                    if area * 10 >= totals[&gt][2] {
                        *by_ref.entry(gt).or_default() += 1;
                        *by_pred.entry(pred).or_default() += 1;
                    }
                }
                let splits = by_ref.values().filter(|&&x| x > 1).count();
                let merged = by_pred.values().filter(|&&x| x > 1).count();
                diagnostics.push(serde_json::json!({"matched":matched,"merge_links":by_pred.values().map(|&x|x-1).sum::<usize>(),"split_refs":splits,"merged_predictions":merged,"missed_refs":totals.len()-by_ref.len(),"count":a.report.particles.len()}));
            }
            if mode >= 2 && choice.is_none() {
                scores.push(None);
                continue;
            }
            scores.push((denom > 0).then(|| 2. * overlap as f64 / denom as f64));
        }
        println!(
            "{}",
            serde_json::json!({"id":id,"reference":result,"dice_bright_dark":&scores[..2],"auto":scores[2],"choice":choice,"geodesic":scores[3],"conservative":scores[4],"leveled":scores[5],"diagnostics":diagnostics})
        );
    }
    Ok(())
}
