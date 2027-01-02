pub mod boundary;
mod refine;
use liji_measure::{geometry, roi};
pub mod particles;
pub mod revise;
mod split;

pub mod validation;

pub mod shape;

pub mod spatial;

#[test]
fn uniform_no_recommendation() {
    let f = roi::Frame {
        w: 32,
        h: 32,
        bits: 8,
        gray: vec![50; 1024],
        rgb: vec![],
    };
    assert!(particles::recommend(&f, None).is_none());
}

#[test]
fn auto_polarity() {
    for bits in [8, 16] {
        for dark in [true, false] {
            let gray = (0..4096)
                .map(|i| {
                    if ((16..48).contains(&(i % 64)) && (16..48).contains(&(i / 64))) == dark {
                        0
                    } else if bits == 8 {
                        255
                    } else {
                        65535
                    }
                })
                .collect();
            let f = roi::Frame {
                w: 64,
                h: 64,
                bits,
                gray,
                rgb: vec![],
            };
            let s = particles::recommend(&f, None).unwrap();
            assert_eq!(s.dark ^ s.adaptive, dark);
            let a = particles::analyze(&f, None, 1., s).unwrap();
            assert_ne!(a.labels[32 * 64 + 32], 0);
            assert_eq!(a.labels[0], 0);
        }
    }
}

#[test]
fn plateau_vs_boundary() {
    let mut mask = vec![0; 110 * 36];
    for y in 5..31 {
        mask[y * 110 + 5..y * 110 + 105].fill(1);
    }
    let mut gray = vec![120; mask.len()];
    let run = |g: &[u16]| {
        boundary::partition(&mask, g, 110, 2600, 8, true)
            .unwrap_or_else(|| mask.iter().map(|&v| v as u32).collect())
    };
    let output = run(&gray);
    assert_eq!(output.iter().max(), Some(&1));
    for (i, v) in gray.iter_mut().enumerate() {
        if i % 110 >= 55 {
            *v = 210;
        }
    }
    let p = run(&gray);
    assert_eq!(p.iter().max(), Some(&2));
    assert_ne!(p[18 * 110 + 54], p[18 * 110 + 55]);
}
#[test]
fn illumination_ramp() {
    for bits in [8, 16] {
        let mut f = roi::Frame {
            w: 240,
            h: 100,
            gray: vec![0; 24000],
            bits,
            rgb: vec![],
        };
        for (i, v) in f.gray.iter_mut().enumerate() {
            let x = (i % 240) as i32;
            let y = (i / 240) as i32;
            let disk = [40, 120, 200]
                .iter()
                .any(|&c| (x - c) * (x - c) + (y - 50) * (y - 50) <= 81);
            *v = (90 + x / 2 - if disk { 60 } else { 0 }) as u16 * if bits == 8 { 1 } else { 257 };
        }
        let s = particles::Settings {
            background: 24,
            dark: true,
            min_um: 0.,
            max_um: 500.,
            drop_border: false,
            ..Default::default()
        };
        let a = particles::analyze(&f, None, 1., s).unwrap();
        assert_eq!(a.report.particles.len(), 3);
        for p in &a.report.particles {
            assert!(p.area_px.abs_diff(253) < 15);
        }
    }
}

#[test]
fn protected_neck_and_exclusion() {
    let mut mask = vec![0u8; 96 * 64];
    for y in 0i32..64 {
        for x in 0i32..96 {
            if [29, 66]
                .iter()
                .any(|&a| (x - a).pow(2) + (y - 32).pow(2) <= 20 * 20)
            {
                mask[(y * 96 + x) as usize] = 1;
            }
        }
    }
    let n = mask.iter().filter(|&&v| v > 0).count();
    let gray: Vec<u16> = mask.iter().map(|&v| v as u16 * 30000).collect();
    let out = boundary::partition(&mask, &gray, 96, n, 16, true).unwrap();
    assert_eq!(out.iter().max(), Some(&2));
    assert_eq!(out.iter().filter(|&&v| v != 0).count(), n);
    let f = roi::Frame {
        w: 96,
        h: 64,
        gray,
        bits: 16,
        rgb: vec![],
    };
    let m = (0..96 * 64)
        .map(|i| u8::from(i % 96 >= 48))
        .collect::<Vec<_>>();
    let s = particles::Settings {
        background: 24,
        geodesic: true,
        conservative: true,
        ..Default::default()
    };
    let a = particles::analyze(&f, Some(&m), 0.1, s).unwrap();
    assert!(a
        .labels
        .iter()
        .zip(m)
        .all(|(&v, excluded)| excluded == 0 || v == 0));
    assert!(particles::analyze(
        &f,
        None,
        1.,
        particles::Settings {
            background: usize::MAX,
            ..s
        }
    )
    .is_err());
}
