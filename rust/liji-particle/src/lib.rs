pub mod boundary;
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
