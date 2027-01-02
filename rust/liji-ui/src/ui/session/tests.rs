use super::*;
use std::fs;
struct Scratch(PathBuf);
impl Scratch {
    fn new() -> Self {
        use std::sync::atomic::{AtomicUsize, Ordering};
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        loop {
            let id = NEXT.fetch_add(1, Ordering::Relaxed);
            let p = std::env::temp_dir().join(format!("liji-next-{}-{id}", std::process::id()));
            match fs::create_dir(&p) {
                Ok(()) => return Self(p),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => panic!("could not create scratch directory: {e}"),
            }
        }
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        for f in fs::read_dir(&self.0).unwrap().flatten() {
            let _ = fs::remove_file(f.path());
        }
        let _ = fs::remove_dir(&self.0);
    }
}
fn basic(bits: u8) -> Workspace {
    let mut pixels = vec![0; 120 * 80];
    for y in 20..60 {
        pixels[y * 120 + 40..y * 120 + 80].fill(if bits == 16 { 30008 } else { 180 });
    }
    let rgb = pixels
        .iter()
        .flat_map(|&v| {
            [if v == 0 {
                0
            } else if bits == 16 {
                255
            } else {
                180
            }; 3]
        })
        .collect();
    let frame = Frame {
        w: 120,
        h: 80,
        bits,
        gray: pixels,
        rgb,
    };
    let mut v = Lab::view("虚拟目录/测试.png".into(), frame, [0, 80, 0, 120], 0, true);
    v.scale = "0.12345678901234567".into();
    v.group = "A 组".into();
    v.region.points = vec![[10., 10.], [110., 10.], [110., 70.], [10., 70.]];
    v.region.exclusions = vec![vec![[11., 11.], [18., 11.], [18., 18.], [11., 18.]]];
    v.analyze().unwrap();
    v.tool = 6;
    v.pending = vec![[10., 40.], [110., 40.]];
    v.finish().unwrap();
    Workspace {
        views: vec![v],
        ..Default::default()
    }
}
#[test]
fn lossless_images_queries_and_rollback() {
    let dir = Scratch::new();
    let file = dir.0.join("测试.lijn");
    let mut w = basic(16);
    w.views.extend(basic(8).views);
    w.active = 1;
    w.views[1].measure_grains().unwrap();
    w.save_project(&file).unwrap();
    let bytes = fs::read(&file).unwrap();
    assert!(!String::from_utf8_lossy(&bytes).contains("虚拟目录"));
    let mut recovered = Workspace::default();
    recovered.recover(&file).unwrap();
    for (orig, new) in w.views.iter().zip(&recovered.views) {
        assert_eq!(
            orig.frame.as_ref().unwrap().gray,
            new.frame.as_ref().unwrap().gray
        );
        assert_eq!(
            orig.result.as_ref().unwrap().target,
            new.result.as_ref().unwrap().target
        );
        assert_eq!(orig.records[0].1.value, new.records[0].1.value);
        assert_eq!(orig.calibration(), new.calibration());
    }
    assert_eq!(recovered.active, 1);
    recovered.views[0].pending.push([1., 1.]);
    assert!(recovered.save_project(&file).is_err());
    assert_eq!(bytes, fs::read(&file).unwrap());
    recovered.views[0].pending.clear();
    recovered.save_project(&file).unwrap();
    let mut bad = bytes.clone();
    *bad.last_mut().unwrap() ^= 1;
    for raw in [&bad[..], &bytes[..100], b"bad".as_slice()] {
        fs::write(&file, raw).unwrap();
        assert!(recovered.recover(&file).is_err());
        assert_eq!(recovered.views.len(), 2);
    }
    w.save_project(&file).unwrap();
    let (mut doc, frames) = store::load(&file).unwrap();
    doc.sources[0].fields[0].fingerprint ^= 1;
    store::save(&file, &doc, &frames.iter().collect::<Vec<_>>()).unwrap();
    assert!(recovered.recover(&file).is_err());
    assert_eq!(recovered.active, 1);
}
#[test]
fn template_is_parameter_only_and_transactional() {
    let dir = Scratch::new();
    let path = dir.0.join("模板.lijit");
    let mut w = basic(8);
    w.views.extend(basic(8).views);
    let s = Settings {
        offset: -13,
        split: false,
        dark: true,
        ..Default::default()
    };
    store::write_template(&path, s).unwrap();
    let raw = fs::read_to_string(&path).unwrap();
    let doc: serde_json::Value = serde_json::from_str(&raw).unwrap();
    assert_eq!(doc.as_object().unwrap().len(), 3);
    assert_eq!(doc["parameters"].as_object().unwrap().len(), 8);
    let original = w.views[0].scale.clone();
    w.views[1].picks.push([1., 1.]);
    assert!(w.apply_template(s, true).is_err());
    assert!(w.views[0].settings == Settings::default());
    w.views[1].picks.clear();
    assert_eq!(
        w.apply_template(store::read_template(&path).unwrap(), true),
        Ok(2)
    );
    assert_eq!(w.views[0].scale, original);
    assert_eq!(w.views[0].group, "A 组");
    assert!(w.views[0].result.is_some());
    for key in ["adaptive", "sensitivity"] {
        let mut bad = doc.clone();
        bad["parameters"][key] = true.into();
        fs::write(&path, bad.to_string()).unwrap();
        assert!(store::read_template(&path).is_ok());
    }
    fs::write(&path, vec![0; 16385]).unwrap();
    assert!(store::read_template(&path).is_err());
}
#[test]
#[ignore = "requires a local SEM figure with calibrated bars"]
fn real_session() {
    let dir = Scratch::new();
    let file = dir.0.join("real.lijn");
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    w.open(std::env::var_os("LAB_TEST_IMAGE").unwrap().into());
    w.assign_length().unwrap();
    let mut total = 0;
    let mut reference = vec![];
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.mask = true;
        v.analyze().unwrap();
        v.measure_grains().unwrap();
        v.group = format!("组 {}", v.index.div_ceil(2));
        v.grain_view = true;
        v.tool = 3;
        v.pending = vec![[0., 0.], [v.bounds[3] as f64 - v.bounds[2] as f64, 10.]];
        v.finish().unwrap();
        let a = v.grains.as_ref().unwrap();
        let first = a.report.particles[0].mask_index;
        let j = a
            .labels
            .iter()
            .position(|&l| l as usize == first + 1)
            .unwrap();
        let width = v.frame.as_ref().unwrap().w;
        total += a.report.particles.len();
        reference.push((a.labels.clone(), serde_json::to_vec(&a.report).unwrap()));
        v.mode = Tool::Exclude;
        v.picks = vec![[(j % width) as f64 + 0.5, (j / width) as f64 + 0.5]];
        v.correct();
        assert_eq!(v.changes.len(), 1);
    }
    assert!(!reference.is_empty());
    w.compare = true;
    w.save_project(&file).unwrap();
    let mut new = Workspace::default();
    new.recover(&file).unwrap();
    assert_eq!(new.active, w.active);
    assert!(new.compare);
    let before = w.export_set(&dir.0).unwrap();
    let after = new.export_set(&dir.0).unwrap();
    for item in fs::read_dir(before).unwrap() {
        let f = item.unwrap();
        assert!(
            fs::read(f.path()).unwrap() == fs::read(after.join(f.file_name())).unwrap(),
            "changed export {:?}",
            f.file_name()
        );
    }
    for (i, (v, b)) in new.views.iter_mut().zip(&w.views).enumerate().skip(1) {
        assert_eq!(v.fingerprint(), b.fingerprint());
        assert!(v.result.as_ref().unwrap().target == b.result.as_ref().unwrap().target);
        assert!(v.grains.as_ref().unwrap().labels == b.grains.as_ref().unwrap().labels);
        v.undo_grain();
        let a = v.grains.as_ref().unwrap();
        assert!(a.labels == reference[i - 1].0);
        assert!(serde_json::to_vec(&a.report).unwrap() == reference[i - 1].1);
    }
    println!(
        "Verified {} fields, {} original particles, {} bytes",
        reference.len(),
        total,
        fs::metadata(file).unwrap().len()
    );
}

#[test]
fn replay_and_undo_shapes() {
    let dir = Scratch::new();
    let path = dir.0.join("shapes.lijn");
    let mut ws = basic(8);
    let v = &mut ws.views[0];
    v.measure_grains().unwrap();
    let initial = v.grains.as_ref().unwrap().labels.clone();
    for (tool, pts) in [
        (Tool::Split, vec![[55., 30.], [60., 5.], [60., 75.]]),
        (
            Tool::Transfer,
            vec![
                [55., 30.],
                [68., 30.],
                [58., 28.],
                [62., 28.],
                [62., 32.],
                [58., 32.],
            ],
        ),
        (Tool::Merge, vec![[55., 30.], [68., 30.]]),
        (
            Tool::Redraw,
            vec![[55., 30.], [43., 22.], [72., 22.], [72., 48.], [43., 48.]],
        ),
        (
            Tool::Add,
            vec![[5., 20.], [20., 20.], [20., 40.], [5., 40.]],
        ),
    ] {
        v.mode = tool;
        v.picks = pts;
        let n = v.changes.len();
        v.correct();
        assert_eq!(v.changes.len(), n + 1, "{}", v.note);
    }
    ws.save_project(&path).unwrap();
    let mut other = Workspace::default();
    other.recover(&path).unwrap();
    assert_eq!(other.views[0].changes.len(), 5);
    assert!(
        other.views[0].grains.as_ref().unwrap().labels
            == ws.views[0].grains.as_ref().unwrap().labels
    );
    for _ in 0..5 {
        other.views[0].undo_grain();
    }
    assert!(other.views[0].grains.as_ref().unwrap().labels == initial);
}

#[test]
fn parallel_fields_preserve_order_and_native_values() {
    let mut w = basic(8);
    w.views.extend(basic(16).views);
    w.views[0].file = Some("a.png".into());
    w.views[1].file = Some("b.png".into());
    let mut expected = Vec::new();
    for v in &mut w.views {
        v.measure_grains().unwrap();
        expected.push(v.grains.take().unwrap().labels);
    }
    w.queue.extend([1, 0]);
    w.pump();
    assert!(w.busy());
    assert!(w.validate_import().is_err());
    while w.busy() {
        w.pump();
        std::thread::sleep(std::time::Duration::from_millis(1));
    }
    for (v, e) in w.views.iter().zip(expected) {
        assert_eq!(v.grains.as_ref().unwrap().labels, e);
    }
    let dir = Scratch::new();
    let path = dir.0.join("dual.lijn");
    w.save_project(&path).unwrap();
    w.recover(&path).unwrap();
    assert_eq!(w.views[1].frame.as_ref().unwrap().bits, 16);
}
#[test]
fn mismatched_python_image_does_not_replace_workspace() {
    let dir = Scratch::new();
    let mut w = basic(8);
    let f = w.views[0].frame.as_ref().unwrap();
    image::save_buffer(
        dir.0.join("input.png"),
        &f.rgb,
        120,
        80,
        image::ColorType::Rgb8,
    )
    .unwrap();
    let path = dir.0.join("python.liji");
    let mut doc = serde_json::json!({"format":"liji/1","source":"input.png","folder":false,
 "images":[{"file":"input.png","panel":null,"bounds":[],"bar":null,"shape":[80,120,3],"dtype":"uint8","sha256":"mismatch"}],
 "saved":{"index":0,"mode":"roi","scale":"1 nm","images":{},"min_d":0.5,"max_d":20,"offset":0,"ws":true,"invert":false,"border":true,"adaptive":false,"sensitivity":false,"auto":true,"dark":false,"panel_mask":false,"lines":2,"spacing":4}});
    fs::write(&path, doc.to_string()).unwrap();
    assert!(w.recover(&path).unwrap_err().contains("像素"));
    assert!(w.views[0].result.is_some());
    use sha2::{Digest, Sha256};
    doc["images"][0]["sha256"] = format!(
        "{:x}",
        Sha256::digest(&w.views[0].frame.as_ref().unwrap().rgb)
    )
    .into();
    fs::write(&path, doc.to_string()).unwrap();
    w.recover(&path).unwrap();
    assert_eq!(w.views[0].scale, "0.001");
    assert!(w.project.is_none());
    doc["saved"]["images"]["0"] = serde_json::json!({"measures":[{"kind":"length","points":[[1,1],[11,1]],"expected_um":0.01}],"roi":[[[],[]],[ [[2,2],[25,2],[25,30],[2,30]],[]]],"edits":[],"digest":"","calibration":[2,2]});
    doc["saved"]["adaptive"] = true.into();
    doc["saved"]["sensitivity"] = true.into();
    fs::write(&path, doc.to_string()).unwrap();
    w.recover(&path).unwrap();
    let v = &mut w.views[0];
    assert!(v.settings.adaptive && v.settings.sensitivity);
    assert_eq!(v.checks.reference_um[&0], 0.01);
    assert_eq!(v.checks.relative().unwrap(), Some(0.01));
    assert_eq!(v.roi_history.len(), 1);
    assert!(v.result.is_none());
    assert_eq!(v.region.points.len(), 4);
    v.undo();
    assert!(v.region.points.is_empty());
    doc["saved"]["images"]["0"]["calibration"] = serde_json::json!([2, 0]);
    fs::write(&path, doc.to_string()).unwrap();
    assert!(w.recover(&path).is_err());
    assert_eq!(w.views[0].checks.relative().unwrap(), Some(0.01));
    doc["source"] = "../input.png".into();
    fs::write(&path, doc.to_string()).unwrap();
    assert!(w.recover(&path).is_err());
}

#[test]
fn material_project_and_export() {
    let dir = Scratch::new();
    let mut w = basic(16);
    let v = &mut w.views[0];
    v.scale = "0.25".into();
    v.region.dark = true;
    v.analyze().unwrap();
    let map = v.result.as_ref().unwrap();
    assert_eq!(map.stats.valid, 6000 - 49);
    assert_eq!(map.stats.target, 6000 - 49 - 1600);
    v.material.pores = true;
    v.measure_grains().unwrap();
    v.material.grains = true;
    v.tool = 7;
    for y in [35., 45.] {
        v.pending = vec![[10., y], [110., y]];
        v.finish().unwrap();
        let r = &v.records.last().unwrap().1;
        assert_eq!(r.sections.iter().flatten().count(), 5);
        assert!((r.value - 10.).abs() < 1e-10);
    }
    v.tool = 8;
    v.pending = vec![[40., 34.], [80., 34.]];
    v.finish().unwrap();
    v.tool = 9;
    v.pending = vec![[10., 17.], [110., 17.]];
    assert!(v.finish().is_err());
    v.crossings = "5".into();
    v.finish().unwrap();
    v.material.relative = "1".into();
    v.material.other = "0".into();
    v.material.coverage = "2".into();
    v.material.independent = true;
    let path = dir.0.join("materials.lijn");
    w.save_project(&path).unwrap();
    w.recover(&path).unwrap();
    let v = &mut w.views[0];
    assert!(v.material.pores && v.material.grains && v.material.independent);
    let out = v.save_materials(&dir.0).unwrap();
    let doc: serde_json::Value =
        serde_json::from_slice(&fs::read(out.join("materials.json")).unwrap()).unwrap();
    assert_eq!(doc["intercepts"]["mean"], 5.);
    let rows = doc["series"].as_array().unwrap();
    let film = rows.iter().find(|v| v["series"] == "film").unwrap();
    assert!((film["uncertainty"]["expanded"].as_f64().unwrap() - 0.2).abs() < 1e-10);
    assert!(rows.iter().find(|v| v["series"] == "film-manual").unwrap()["uncertainty"].is_null());
    for name in ["film", "film-manual", "area", "grains"] {
        assert_eq!(
            image::image_dimensions(out.join(format!("{name}.png"))).unwrap(),
            (3600, 2200)
        );
        assert!(fs::read_to_string(out.join(format!("{name}.svg")))
            .unwrap()
            .ends_with("</svg>"));
    }
    for item in fs::read_dir(&out).unwrap() {
        fs::remove_file(item.unwrap().path()).unwrap();
    }
    fs::remove_dir(out).unwrap();
    v.invalidate();
    assert!(!v.material.pores);
}

#[test]
fn scan_profiles_and_validation_roundtrip() {
    let temp = Scratch::new();
    let mut w = basic(16);
    let v = &mut w.views[0];
    v.scale = "0.25".into();
    v.result = None;
    v.tool = 10;
    v.spacing = 2;
    v.pending = vec![[10., 30.], [110., 30.], [110., 70.]];
    v.finish().unwrap();
    let r = &v.records.last().unwrap().1;
    assert_eq!(r.sections.len(), 21);
    assert!((r.value - 10.).abs() < 1e-10);
    assert!(r.sections.last().unwrap().is_none());
    v.settings.geodesic = true;
    v.measure_grains().unwrap();
    let mut mask = vec![0u8; 120 * 80];
    for y in 20..60 {
        mask[y * 120 + 40..y * 120 + 80].fill(255)
    }
    let path = temp.0.join("ref.png");
    image::save_buffer(&path, &mask, 120, 80, image::ColorType::L8).unwrap();
    v.validate_png(&path).unwrap();
    assert!(v.review.as_ref().unwrap().scores.dice.unwrap() > 0.98);
    let d = v.save_materials(&temp.0).unwrap();
    assert!(d.join("validation.json").exists());
    let csv = fs::read_to_string(d.join("profile-002.csv")).unwrap();
    assert_eq!(csv.lines().count(), 22);
    assert!(csv.ends_with(",,false\n"));
    for f in fs::read_dir(&d).unwrap() {
        fs::remove_file(f.unwrap().path()).unwrap();
    }
    fs::remove_dir(d).unwrap();
    let file = temp.0.join("scan.lijn");
    w.save_project(&file).unwrap();
    w.recover(&file).unwrap();
    let v = &w.views[0];
    assert!(v.review.is_none() && v.settings.geodesic);
    assert_eq!(v.records.last().unwrap().1.sections.len(), 21);
    let path = temp.0.join("mode.lijit");
    store::write_template(&path, v.settings).unwrap();
    assert!(store::read_template(&path).unwrap().geodesic);
}

#[test]
#[ignore = "requires a local SEM composite"]
fn enhanced_replay_and_mask_exclusion() {
    let dir = Scratch::new();
    let file = dir.0.join("private.lijn");
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    w.open(std::env::var_os("LAB_TEST_IMAGE").unwrap().into());
    w.assign_length().unwrap();
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.settings.geodesic = true;
        v.measure_grains().unwrap();
        let f = v.frame.as_ref().unwrap();
        let a = v.grains.as_ref().unwrap();
        let m = v.bar.unwrap().mask(f, v.legacy);
        assert!(a.labels.iter().zip(&m).all(|(&id, &m)| m == 0 || id == 0));
        assert!(a.edges.contains(&2));
    }
    w.save_project(&file).unwrap();
    w.recover(&file).unwrap();
    assert!(w
        .views
        .iter()
        .filter(|v| v.included)
        .all(|v| v.settings.geodesic && v.grains.is_some()));
}

#[test]
fn concurrent_scratch_paths_are_distinct() {
    let dirs: Vec<_> = (0..16)
        .map(|_| std::thread::spawn(Scratch::new))
        .collect::<Vec<_>>()
        .into_iter()
        .map(|t| t.join().unwrap())
        .collect();
    let unique: std::collections::HashSet<_> = dirs.iter().map(|d| &d.0).collect();
    assert_eq!(unique.len(), dirs.len());
}

#[test]
fn draft_previous_and_corruption() {
    let dir = Scratch::new();
    let p = dir.0.join("project.lijn");
    let mut w = basic(8);
    w.manual_checkpoint(&p).unwrap();
    w.project = Some(p.clone());
    let original = fs::read(&p).unwrap();
    w.views[0].group = "B".into();
    w.views[0].checks.calibration = Some([2., 2.]);
    w.draft_checkpoint(&p).unwrap();
    let d = recovery::side(&p).join("draft.lijn");
    assert_eq!(original, fs::read(&p).unwrap());
    let mut restored = Workspace::default();
    restored.recover(&d).unwrap();
    assert_eq!(restored.views[0].group, "B");
    assert_eq!(restored.views[0].checks.relative().unwrap(), Some(0.01));
    w.manual_checkpoint(&p).unwrap();
    assert_eq!(
        original,
        fs::read(recovery::side(&p).join("previous.lijn")).unwrap()
    );
    fs::write(&d, b"broken").unwrap();
    assert!(restored.recover(&d).is_err());
    assert_eq!(restored.views[0].group, "B");
}
#[test]
fn calibrated_checks_and_sensitivity() {
    let dir = Scratch::new();
    let mut ws = basic(8);
    let v = &mut ws.views[0];
    v.tool = 3;
    v.pending = vec![[10., 10.], [20., 10.]];
    v.finish().unwrap();
    v.checks.reference_um.insert(1, 1.);
    v.settings.sensitivity = true;
    v.measure_grains().unwrap();
    assert!(v.quality_row(1).unwrap().contains(",otsu_offset,"));
    v.export_checks(&dir.0).unwrap();
    let text = fs::read_to_string(dir.0.join("reference_checks.csv")).unwrap();
    assert!(text.contains("length,1.234567"));
    let p = dir.0.join("saved.lijn");
    ws.save_project(&p).unwrap();
    ws.recover(&p).unwrap();
    assert_eq!(ws.views[0].checks.reference_um[&1], 1.);
    assert_eq!(ws.views[0].tool, 3);
    ws.views[0].undo();
    assert!(ws.views[0].checks.reference_um.is_empty());
}

#[test]
fn timer_and_interrupted_recovery() {
    let dir = Scratch::new();
    let p = dir.0.join("timer.lijn");
    let mut w = basic(8);
    w.manual_checkpoint(&p).unwrap();
    w.project = Some(p.clone());
    w.views[0].group = "草稿".into();
    let ctx = egui::Context::default();
    let draft = recovery::side(&p).join("draft.lijn");
    w.recovery.last = Some(std::time::Instant::now() - std::time::Duration::from_secs(31));
    w.views[0].pending.push([1., 1.]);
    let _ = ctx.run(Default::default(), |ctx| w.auto_checkpoint(ctx));
    assert!(!draft.exists());
    w.views[0].pending.clear();
    let _ = ctx.run(Default::default(), |ctx| w.auto_checkpoint(ctx));
    assert!(draft.exists());
    let mut next = Workspace::default();
    next.open_revision(&p, 1).unwrap();
    assert_eq!(next.views[0].group, "草稿");
    assert!(next.project.is_none());
    next.open_revision(&p, 0).unwrap();
    assert_eq!(next.views[0].group, "A 组");
}
#[test]
fn adaptive_depth_and_polarity() {
    let mut w = basic(16);
    w.views[0].settings.adaptive = true;
    assert!(w.views[0].measure_grains().is_err());
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.settings.adaptive = true;
    v.settings.split = false;
    v.measure_grains().unwrap();
    let a = v.grains.take().unwrap();
    v.settings.dark = true;
    v.measure_grains().unwrap();
    assert!(a
        .labels
        .iter()
        .zip(&v.grains.as_ref().unwrap().labels)
        .all(|(&x, &y)| (x == 0) != (y == 0)));
}

#[test]
fn interactive_job_matches_serial_and_discards_safely() {
    let mut ws = basic(8);
    let v = &mut ws.views[0];
    v.measure_grains().unwrap();
    let original = v.fingerprint().unwrap();
    v.start_analysis().unwrap();

    assert!(v.start_analysis().is_err());
    v.finish_job().unwrap();
    assert_eq!(v.fingerprint().unwrap(), original);
    v.settings.dark = true;
    v.start_analysis().unwrap();
    v.job.as_mut().unwrap().discard = true;
    v.finish_job().unwrap();
    assert_eq!(v.fingerprint().unwrap(), original);
}
#[test]
fn localized_ui_keeps_data() {
    let mut w = basic(8);
    let v = &mut w.views[0];
    let before = v.fingerprint().unwrap();
    let ctx = egui::Context::default();
    for night in [false, true] {
        for en in [true, false] {
            locale::set(en, night, &ctx);
            assert_eq!(
                t("识别颗粒"),
                if en {
                    "Segment particles"
                } else {
                    "识别颗粒"
                }
            );
            assert_ne!(ink(), surface());
            assert_eq!(v.fingerprint().unwrap(), before);
        }
    }
    locale::set(false, false, &ctx);
}

#[test]
fn paired_background_and_serial_reference_agree() {
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.measure_grains().unwrap();
    let before = v.fingerprint().unwrap();
    let dir = Scratch::new();
    v.smoke_studio(&dir.0).unwrap();
    assert_eq!(v.fingerprint().unwrap(), before);
    let f = v.frame.as_ref().unwrap();
    for (i, geodesic) in [false, true].into_iter().enumerate() {
        let expected = particles::analyze(
            f,
            None,
            v.calibration().unwrap().unwrap(),
            Settings {
                split: true,
                geodesic,
                ..v.settings
            },
        )
        .unwrap();
        let img = image::open(
            dir.0
                .join("comparison")
                .join(["standard.png", "enhanced.png"][i]),
        )
        .unwrap()
        .into_rgb8();
        assert_eq!(img.as_raw(), &expected.overlay(f));
    }
}

#[test]
fn preference_roundtrip() {
    let d = Scratch::new();
    let ctx = egui::Context::default();
    preferences::load(Some(&d.0));
    for (en, dark) in [(true, true), (false, true), (true, false)] {
        locale::set(en, dark, &ctx);
        preferences::store().unwrap();
        let p = preferences::load(Some(&d.0));
        assert_eq!((p.english, p.dark), (en, dark));
    }
    fs::write(d.0.join("preferences.json"), "{").unwrap();
    let p = preferences::load(Some(&d.0));
    assert!(!p.english && !p.dark);
}
#[test]
fn abrupt_exit_recovery() {
    const KEY: &str = "LIJI_TEST_CHILD_DIR";
    if let Some(dir) = std::env::var_os(KEY) {
        let p = PathBuf::from(dir).join("exit.lijn");
        assert!(!p.exists());
        let mut w = basic(8);
        w.manual_checkpoint(&p).unwrap();
        w.views[0].group = "draft".into();
        w.draft_checkpoint(&p).unwrap();
        std::process::exit(71)
    }
    let d = Scratch::new();
    let status = std::process::Command::new(std::env::current_exe().unwrap())
        .args(["abrupt_exit_recovery", "--test-threads=1"])
        .env(KEY, &d.0)
        .status()
        .unwrap();
    assert_eq!(status.code(), Some(71));
    let p = d.0.join("exit.lijn");
    let mut w = Workspace::default();
    w.open_revision(&p, 1).unwrap();
    assert_eq!(w.views[0].group, "draft");
    w.open_revision(&p, 0).unwrap();
    fs::write(recovery::side(&p).join("draft.lijn"), b"broken").unwrap();
    assert!(w.open_revision(&p, 1).is_err());
    assert_eq!(w.views[0].group, "A 组");
}
#[test]
#[ignore = "local image required"]
fn large_project_replay() {
    let d = Scratch::new();
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    for i in 0..8 {
        let p = d.0.join(format!("repeat-{i}.png"));
        fs::copy(std::env::var_os("LAB_TEST_IMAGE").unwrap(), &p).unwrap();
        w.open(p);
    }
    w.assign_length().unwrap();
    let mut expected = vec![];
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.measure_grains().unwrap();
        expected.push(v.fingerprint().unwrap());
    }
    assert!(expected.len() >= 8);
    let file = d.0.join("large.lijn");
    w.save_project(&file).unwrap();
    drop(w);
    let mut w = Workspace::default();
    w.recover(&file).unwrap();
    assert_eq!(
        expected,
        w.views
            .iter()
            .filter(|v| v.included)
            .map(|v| v.fingerprint().unwrap())
            .collect::<Vec<_>>()
    );
    eprintln!("Verified {} replayed fields", expected.len());
}

#[test]
fn cache_tracks_exact_values_and_english_report_preserves_names() {
    let mut w = basic(8);
    w.views[0].measure_grains().unwrap();
    w.check_cached(false);
    w.check_cached(true);
    w.views[0].group = "颗粒 <A>".into();
    w.check_cached(false);
    let dir = Scratch::new();
    locale::set(true, false, &egui::Context::default());
    let export = w.export_set(&dir.0).unwrap();
    let html = fs::read_to_string(export.join("report.html")).unwrap();
    assert!(html.contains("Particle size analysis") && html.contains("颗粒 &lt;A&gt;"));
    w.views[0].grains.as_mut().unwrap().report.particles[0].diameter_um += 0.000001;
    w.check_cached(false);
    w.views[0].included = false;
    w.check_cached(false);
}

#[test]
fn saved_regions_boundary_pores_and_profile_export() {
    let d = Scratch::new();
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.measure_grains().unwrap();
    let mut region = v.region.clone();
    region.exclusions.clear();
    for (right, complete_only) in [(100., true), (65., false), (65., true)] {
        region.points = vec![[10., 10.], [right, 10.], [right, 70.], [10., 70.]];
        v.regions.push(store::SavedRoi {
            region: region.clone(),
            mask: false,
            pores: true,
            complete_only,
        });
    }
    let p = d.0.join("local.lijn");
    w.save_project(&p).unwrap();
    let mut next = Workspace::default();
    next.recover(&p).unwrap();
    let v = &next.views[0];
    let out = v.save_materials(&d.0).unwrap();
    let data: serde_json::Value =
        serde_json::from_slice(&fs::read(out.join("regions.json")).unwrap()).unwrap();
    assert_eq!(
        fs::read_to_string(out.join("regions.csv"))
            .unwrap()
            .lines()
            .count(),
        4
    );
    let rows = data["regions"].as_array().unwrap();
    assert_eq!(rows.len(), 3);
    assert_eq!(rows[0]["pores"]["complete"], 1);
    assert_eq!(rows[0]["pores"]["bins"][9], 1);
    let diameter = rows[0]["pores"]["diameters"][0].as_f64().unwrap();
    assert!(
        (diameter - 2. * (1600. / std::f64::consts::PI).sqrt() * v.calibration().unwrap().unwrap())
            .abs()
            < 1e-12
    );
    assert_eq!(rows[1]["pores"]["truncated"], 1);
    assert_eq!(rows[1]["pores"]["complete"], 0);
    assert_eq!(rows[1]["particle_ids"].as_array().unwrap().len(), 1);
    assert_eq!(rows[2]["particle_ids"].as_array().unwrap().len(), 0);
    let csv = fs::read_to_string(out.join("morphology.csv")).unwrap();
    assert!(csv.lines().all(|line| line.split(',').count() == 20));
    let folder = d.0.join("variation");
    fs::create_dir(&folder).unwrap();
    v.quantitative_export(
        &folder,
        &[
            (1, 0.5, vec![Some(2.), None, Some(4.), Some(6.)]),
            (2, 1., vec![Some(2.)]),
        ],
    )
    .unwrap();
    let text = fs::read_to_string(folder.join("uniformity.csv")).unwrap();
    assert!(text.contains("1,um,3,4,4,2,50,2,0,6,1.5,4"));
    assert!(text.contains("2,um,1,1,2,,,"));
}
#[test]
#[ignore = "local SEM image"]
fn real_regions_partition() {
    let d = Scratch::new();
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    w.open(std::env::var_os("LAB_TEST_IMAGE").unwrap().into());
    w.assign_length().unwrap();
    let mut count = 0;
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.measure_grains().unwrap();
        let f = v.frame.as_ref().unwrap();
        let (width, height) = (f.w as f64, f.h as f64);
        let mid = (width / 2.).floor();
        for (a, b) in [(0., mid), (mid, width)] {
            let region = Region {
                points: vec![[a, 0.], [b, 0.], [b, height], [a, height]],
                ..Default::default()
            };
            v.regions.push(store::SavedRoi {
                region,
                mask: false,
                pores: false,
                complete_only: false,
            });
        }
        let out = v.save_materials(&d.0).unwrap();
        let data: serde_json::Value =
            serde_json::from_slice(&fs::read(out.join("regions.json")).unwrap()).unwrap();
        let mut ids: Vec<_> = data["regions"]
            .as_array()
            .unwrap()
            .iter()
            .flat_map(|r| {
                r["particle_ids"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|x| x.as_u64().unwrap() as usize)
            })
            .collect();
        ids.sort_unstable();
        let particles = &v.grains.as_ref().unwrap().report.particles;
        assert_eq!(
            ids,
            particles.iter().map(|p| p.mask_index).collect::<Vec<_>>()
        );
        for p in particles {
            let m = &p.shape;
            assert!(
                m.min_feret_um > 0.
                    && m.max_feret_um >= m.min_feret_um
                    && m.solidity <= 1.
                    && m.circularity <= 1.
                    && m.aspect_ratio >= 1.
            );
        }
        count += ids.len();
    }
    assert!(count > 0);
    eprintln!("Verified ROI partitions and morphology for {count} particles");
}

#[test]
fn specimen_roundtrip_and_safe_labels() {
    let d = Scratch::new();
    let mut w = basic(8);
    w.views[0].measure_grains().unwrap();
    w.check_cached(false);
    w.views[0].specimen = "样品 <A> & B".into();
    w.check_cached(false);
    w.check_cached(true);
    let p = d.0.join("units.lijn");
    w.save_project(&p).unwrap();
    let mut next = Workspace::default();
    next.recover(&p).unwrap();
    assert_eq!(next.views[0].specimen, "样品 <A> & B");
    let dir = next.export_set(&d.0).unwrap();
    let svg = fs::read_to_string(dir.join("intervals-1.svg")).unwrap();
    assert!(svg.contains("样品 &lt;A&gt; &amp; B"));
    let data: serde_json::Value =
        serde_json::from_slice(&fs::read(dir.join("study.json")).unwrap()).unwrap();
    assert!(data[0]["ci95"].is_null());
    assert_eq!(data[0]["specimens"][0]["fields"][0], 1);
}

#[test]
fn spatial_and_layers_roundtrip() {
    let dir = Scratch::new();
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.measure_grains().unwrap();
    v.records.push((
        Query {
            kind: "layers".into(),
            points: vec![[10., 10.], [10., 22.], [10., 50.]],
            count: 1,
            spacing: 1.,
        },
        Reading {
            value: 0.,
            sections: vec![],
            sd: None,
        },
        None,
    ));
    let p = dir.0.join("layers.lijn");
    w.save_project(&p).unwrap();
    let mut next = Workspace::default();
    next.recover(&p).unwrap();
    let a = next.views[0].save_materials(&dir.0).unwrap();
    let csv = fs::read_to_string(a.join("layers.csv")).unwrap();
    assert_eq!(csv.lines().count(), 3);
    let xs: Vec<f64> = csv
        .lines()
        .skip(1)
        .map(|r| r.split(',').nth(3).unwrap().parse().unwrap())
        .collect();
    let scale = next.views[0].calibration().unwrap().unwrap();
    assert!((xs[0] - 12. * scale).abs() < 1e-12 && (xs[1] - 28. * scale).abs() < 1e-12);
    let records = fs::read_to_string(a.join("spatial.csv")).unwrap();
    assert_eq!(records.lines().count(), 2);
    assert!(a.join("rdf.csv").exists());
    assert!(a.join("contacts.csv").exists() && a.join("spatial.svg").exists());
}

#[test]
fn auto_workflow() {
    let dir = Scratch::new();
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.measure_grains().unwrap();
    v.start_recommended().unwrap();
    v.finish_job().unwrap();
    assert!(v.note.contains("1 → 1"));
    assert!(v.grains.as_ref().unwrap().report.settings == v.settings);
    let out = v.save_materials(&dir.0).unwrap();
    assert!(out.join("rdf.csv").exists());
    let j: serde_json::Value =
        serde_json::from_slice(&fs::read(out.join("spatial.json")).unwrap()).unwrap();
    assert_eq!(j["review"], "limited");
}

#[test]
fn stack_export() {
    let dir = Scratch::new();
    let gray: Vec<u16> = (0..9600)
        .map(|i| match i / 120 {
            10..=24 => 90,
            25..=54 => 190,
            _ => 0,
        })
        .collect();
    let rgb = gray.iter().flat_map(|&v| [v as u8; 3]).collect();
    let frame = Frame {
        w: 120,
        h: 80,
        bits: 8,
        gray,
        rgb,
    };
    let mut v = Lab::view("layers.png".into(), frame, [0, 80, 0, 120], 0, true);
    v.scale = "0.5".into();
    v.tool = 12;
    v.spacing = 5;
    v.pending = vec![[10., 3.], [10., 75.], [60., 3.]];
    v.finish().unwrap();
    let w = Workspace {
        views: vec![v],
        ..Default::default()
    };
    let p = dir.0.join("stack.lijn");
    w.save_project(&p).unwrap();
    let mut ws = Workspace::default();
    ws.recover(&p).unwrap();
    let out = ws.views[0].save_materials(&dir.0).unwrap();
    let csv = fs::read_to_string(out.join("stack.csv")).unwrap();
    assert_eq!(csv.lines().count(), 23);
    for (i, row) in csv.lines().skip(1).enumerate() {
        assert_eq!(
            row.split(',').nth(4).unwrap().parse::<f64>().unwrap(),
            [7.5, 15.][i % 2]
        );
    }
}

#[test]
#[ignore]
fn real_auto() {
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    w.open(std::env::var_os("LAB_TEST_IMAGE").unwrap().into());
    w.assign_length().unwrap();
    let mut fields = 0;
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.start_recommended().unwrap();
        v.finish_job().unwrap();
        let a = v.grains.as_ref().unwrap();
        assert!(a.spatial().rdf.iter().all(|b| b.3.is_finite()));
        eprintln!(
            "Verified auto {} {} {} {}",
            a.report.particles.len(),
            v.settings.adaptive,
            v.settings.dark,
            v.settings.offset
        );
        let labels = a.labels.clone();
        v.measure_grains().unwrap();
        assert!(v.grains.as_ref().unwrap().labels == labels);
        fields += 1;
    }
    assert_eq!(fields, 4);
}

#[test]
fn guarded_detection_roundtrip() {
    let d = Scratch::new();
    let mut w = basic(8);
    let v = &mut w.views[0];
    v.settings.background = 28;
    v.settings.conservative = true;
    v.settings.geodesic = true;
    v.start_recommended().unwrap();
    v.finish_job().unwrap();
    assert_eq!(v.settings.background, 28);
    assert!(!v.settings.adaptive);
    let path = d.0.join("guard.lijit");
    store::write_template(&path, v.settings).unwrap();
    assert!(store::read_template(&path).unwrap() == v.settings);
    let p = d.0.join("guard.lijn");
    w.save_project(&p).unwrap();
    let mut n = Workspace::default();
    n.recover(&p).unwrap();
    assert!(w.views[0].settings == n.views[0].settings);
    assert!(
        w.views[0].grains.as_ref().unwrap().labels == n.views[0].grains.as_ref().unwrap().labels
    );
}

#[test]
#[ignore]
fn real_guarded() {
    let mut w = Workspace {
        views: vec![Lab::empty()],
        common: std::env::var("LAB_TEST_UM").unwrap(),
        ..Default::default()
    };
    w.open(std::env::var_os("LAB_TEST_IMAGE").unwrap().into());
    w.assign_length().unwrap();
    for v in w.views.iter_mut().filter(|v| v.included) {
        v.settings.geodesic = true;
        v.start_recommended().unwrap();
        v.finish_job().unwrap();
        let a = v.grains.as_ref().unwrap();
        let before = a.report.total;
        let fg = a.labels.iter().map(|&v| v != 0).collect::<Vec<_>>();
        v.settings.conservative = true;
        v.measure_grains().unwrap();
        let b = v.grains.as_ref().unwrap();
        assert!(b.report.total <= before && b.labels.iter().map(|&v| v != 0).eq(fg));
        eprintln!(
            "Verified guarded {} {} {} kept {}",
            v.index,
            before,
            b.report.total,
            b.report.particles.len()
        );
        v.settings.background = 24;
        v.settings.adaptive = false;
        v.start_recommended().unwrap();
        v.finish_job().unwrap();
        assert_eq!(v.settings.background, 24);
        eprintln!(
            "Verified background {} {}",
            v.index,
            v.grains.as_ref().unwrap().report.particles.len()
        );
    }
}
