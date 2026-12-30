//! File-based harness. Benchmarks run in the shipped executable without initializing the GUI.
use crate::{
    geometry::Query,
    roi::{analyze, Frame, Region},
};
use serde::Deserialize;
use std::{fs, hint::black_box, path::Path, time::Instant};
#[derive(Deserialize)]
struct Job {
    images: Vec<Case>,
    repeat: usize,
    loops: usize,
}
#[derive(Deserialize)]
struct Case {
    file: String,
    region: Region,
    annotation: Option<String>,
    queries: Vec<Query>,
}
pub fn run(dir: &Path) -> Result<(), Box<dyn std::error::Error>> {
    let job: Job = serde_json::from_slice(&fs::read(dir.join("task.json"))?)?;
    let mut rows = vec![];
    for (i, c) in job.images.into_iter().enumerate() {
        let frame = Frame::load(&dir.join(c.file))?;
        let mask = c.annotation.map(|s| fs::read(dir.join(s))).transpose()?;
        let roi = || analyze(&frame, &c.region, mask.as_deref());
        let readings = || {
            c.queries
                .iter()
                .map(|q| q.read(&frame, c.region.scale))
                .collect::<Vec<_>>()
        };
        let mut rt = vec![];
        let mut gt = vec![];
        for k in 0..=job.repeat {
            let t = Instant::now();
            drop(black_box(roi()));
            let elapsed = t.elapsed().as_secs_f64() * 1000.;
            let t = Instant::now();
            for _ in 0..job.loops {
                drop(black_box(readings()))
            }
            if k != 0 {
                rt.push(elapsed);
                gt.push(t.elapsed().as_secs_f64() * 1000.)
            }
        }
        let result = roi();
        let stats = result
            .map(|v| -> Result<_, std::io::Error> {
                fs::write(dir.join(format!("{i}.valid")), &v.valid)?;
                fs::write(dir.join(format!("{i}.target")), &v.target)?;
                fs::write(dir.join(format!("{i}.overlay")), &v.overlay)?;
                Ok(v.stats)
            })
            .ok()
            .transpose()?;
        rows.push(
            serde_json::json!({"stats":stats,"geometry":readings(),"roi_ms":rt,"geometry_ms":gt}),
        );
    }
    fs::write(dir.join("out.json"), serde_json::to_vec(&rows)?)?;
    Ok(())
}

pub fn panels(file: &Path, dir: &Path, um: f64) -> Result<(), Box<dyn std::error::Error>> {
    let source = Frame::load(file)?;
    let mut rows = vec![];
    for (i, bounds) in source.split().into_iter().enumerate() {
        let f = source.crop(bounds);
        let bar = f.bar();
        f.save_png(&dir.join(format!("{i}.png")))?;
        fs::write(dir.join(format!("{i}.rgb")), &f.rgb)?;
        let gray: Vec<_> = f.gray.iter().flat_map(|v| v.to_le_bytes()).collect();
        fs::write(dir.join(format!("{i}.gray")), gray)?;
        let mut modes = vec![];
        if let Some(b) = bar {
            for legacy in [false, true] {
                let mask = b.mask(&f, legacy);
                let scale = b.scale(um, legacy).ok_or("bad scale")?;
                let region = Region {
                    scale: Some(scale),
                    ..Default::default()
                };
                let result = analyze(&f, &region, Some(&mask)).ok();
                let prefix = format!("{i}.{}", legacy as usize);
                if dir.join("settings.json").is_file() {
                    let settings = serde_json::from_slice(&fs::read(dir.join("settings.json"))?)?;
                    let t = Instant::now();
                    let analysis = crate::particles::analyze(&f, Some(&mask), scale, settings)?;
                    let elapsed = t.elapsed().as_secs_f64();
                    fs::write(
                        dir.join(format!("{prefix}.labels")),
                        analysis
                            .labels
                            .iter()
                            .flat_map(|v| v.to_le_bytes())
                            .collect::<Vec<_>>(),
                    )?;
                    fs::write(
                        dir.join(format!("{prefix}.particles")),
                        serde_json::to_vec(
                            &serde_json::json!({"seconds":elapsed,"report":analysis.report}),
                        )?,
                    )?;
                }
                fs::write(dir.join(format!("{prefix}.mask")), mask)?;
                if let Some(r) = &result {
                    fs::write(dir.join(format!("{prefix}.target")), &r.target)?;
                }
                modes.push(serde_json::json!({"scale":scale,"stats":result.map(|r|r.stats)}));
            }
        }
        rows.push(serde_json::json!({"bounds":bounds,"bar":bar,"modes":modes}));
    }
    fs::write(dir.join("panels.json"), serde_json::to_vec(&rows)?)?;
    Ok(())
}
