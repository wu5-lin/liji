use crate::{
    geometry::{measure, Query},
    roi::{analyze, Frame, Region},
};

fn stripe() -> Frame {
    let mut gray = vec![30000; 80 * 51];
    for row in gray.chunks_exact_mut(80) {
        row[30..50].fill(30008);
    }
    Frame {
        gray,
        w: 80,
        h: 51,
        bits: 16,
        rgb: vec![0; 80 * 51 * 3],
    }
}
#[test]
fn known_triangle() {
    let p = [[0., 0.], [3., 0.], [3., 4.]];
    assert_eq!(measure("length", &[p[0], p[2]], Some(0.5)), Ok(2.5));
    assert_eq!(measure("angle", &p, None), Ok(90.));
    assert_eq!(measure("area", &p, Some(0.5)), Ok(1.5));
}
#[test]
fn reject_invalid_shapes() {
    assert!(measure("area", &[[0., 0.], [4., 4.], [4., 0.], [0., 4.]], None).is_err());
    assert!(measure("length", &[[0., 0.]; 2], None).is_err());
    assert!(measure("area", &[[0., 0.], [2., 0.], [1., 0.], [2., 2.]], None).is_err());
}
#[test]
fn native_width() {
    let q = Query {
        kind: "width".into(),
        points: vec![[10., 25.], [70., 25.]],
        count: 5,
        spacing: 4.,
    };
    let r = q.read(&stripe(), Some(0.5)).unwrap();
    assert_eq!(r.value, 10.);
    assert_eq!(r.sd, Some(0.));
    assert_eq!(r.sections.iter().flatten().count(), 5);
    assert_eq!(r.sections[2], Some([[30., 25.], [50., 25.]]));
}
#[test]
fn native_threshold_and_exclusion() {
    let f = stripe();
    let mut r = Region {
        threshold: Some(30000),
        scale: Some(0.5),
        ..Default::default()
    };
    let s = analyze(&f, &r, None).unwrap().stats;
    assert_eq!(
        (s.valid, s.target, s.percent, s.area),
        (4080, 1020, 25., Some(255.))
    );
    assert_eq!(s.components, vec![(1020, true)]);
    assert!(s.diameters.is_empty());
    r.exclusions
        .push(vec![[30., 0.], [40., 0.], [40., 51.], [30., 51.]]);
    let s = analyze(&f, &r, None).unwrap().stats;
    assert_eq!((s.selected, s.valid, s.target), (4080, 3570, 510));
    r.dark = true;
    assert_eq!(analyze(&f, &r, None).unwrap().stats.target, 3060);
}
#[test]
fn corner_connection_and_annotation() {
    let mut f = stripe();
    f.gray.fill(0);
    f.gray[81] = 10;
    f.gray[162] = 10;
    let r = Region::default();
    assert_eq!(
        analyze(&f, &r, None).unwrap().stats.components,
        vec![(2, false)]
    );
    let mut mask = vec![0; 4080];
    mask[0] = 1;
    assert_eq!(
        analyze(&f, &r, Some(&mask)).unwrap().stats.components,
        vec![(2, true)]
    );
}
