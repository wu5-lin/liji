use crate::{
    geometry::{measure, Query},
    roi::{analyze, Frame, Region},
};

fn stripe() -> Frame {
    let mut gray = vec![30000; 80 * 51];
    for row in gray.as_chunks_mut::<80>().0 {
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

fn field(w: usize, h: usize) -> Frame {
    Frame {
        w,
        h,
        bits: 8,
        gray: vec![80; w * h],
        rgb: vec![80; 3 * w * h],
    }
}
fn paint(f: &mut Frame, ys: std::ops::Range<usize>, xs: std::ops::Range<usize>, v: u16) {
    for y in ys {
        f.gray[y * f.w + xs.start..y * f.w + xs.end].fill(v);
    }
}
#[test]
fn separator_priority_and_order() {
    for color in [0, 255] {
        let mut f = field(490, 460);
        paint(&mut f, 210..215, 0..490, color);
        paint(&mut f, 0..460, 233..245, color);
        assert_eq!(
            f.split(),
            vec![
                [0, 210, 0, 233],
                [0, 210, 245, 490],
                [215, 460, 0, 233],
                [215, 460, 245, 490]
            ]
        );
    }
}
#[test]
fn dark_gutters_can_form_three_columns() {
    let mut f = field(750, 250);
    paint(&mut f, 0..250, 240..242, 0);
    paint(&mut f, 0..250, 500..503, 0);
    assert_eq!(
        f.split(),
        vec![[0, 250, 0, 240], [0, 250, 242, 500], [0, 250, 503, 750]]
    );
    let mut f = field(500, 300);
    paint(&mut f, 0..300, 240..241, 0);
    assert_eq!(f.split(), [f.bounds()]);
}
#[test]
fn asymmetric_rising_edge_has_known_crossing() {
    let mut f = field(240, 220);
    paint(&mut f, 150..167, 60..160, 240);
    paint(&mut f, 150..167, 59..60, 120);
    let b = f.bar().unwrap();
    // Halfway from 80 to 240 is 160. The rising edge reaches it one third
    // of the way from 120 to 240, independent of the number of averaged rows.
    assert_eq!(b.row, 150);
    assert!((b.corrected.left - (59. + 1. / 3.)).abs() < 1e-12);
    assert!((b.legacy.left - (59. + 2. / 3.)).abs() < 1e-12);
    assert_eq!(b.corrected.right, 159.5);
    assert!((b.scale(20., false).unwrap() - 20. / (100. + 1. / 6.)).abs() < 1e-14);
    for v in [0., -1., f64::NAN, f64::INFINITY] {
        assert!(b.scale(v, false).is_none());
    }
}
#[test]
fn longer_bar_beats_first_and_ties_keep_first() {
    let mut f = field(500, 260);
    paint(&mut f, 155..156, 300..380, 250);
    paint(&mut f, 156..170, 300..420, 250);
    let b = f.bar().unwrap();
    assert_eq!(b.row, 156);
    // The first short row also contributes to the peak. At the right edge
    // only 14 rows are bright, so the falling crossing shifts by 1/28 px.
    assert!((b.corrected.width_px - (120. - 1. / 28.)).abs() < 1e-12);
    let m = b.mask(&f, false);
    assert_eq!(m[40 * 500], 1);
    assert_eq!(m[41 * 500], 0);
    assert_eq!(m[81 * 500 + 259], 1);
    assert_eq!(m[186 * 500 + 259], 0);
}
#[test]
fn missing_clipped_short_or_weak_bars_are_rejected() {
    for (a, b, v) in [
        (0, 100, 250),
        (180, 280, 250),
        (100, 179, 255),
        (100, 200, 232),
    ] {
        let mut f = field(280, 220);
        paint(&mut f, 150..167, a..b, v);
        assert!(f.bar().is_none());
    }
    let mut f = field(280, 220);
    paint(&mut f, 150..151, 100..200, 250);
    assert!(f.bar().is_none());
}
#[test]
fn detection_keeps_native_depth() {
    let mut f = field(240, 220);
    f.bits = 16;
    f.gray.fill(30000);
    for y in 150..167 {
        f.rgb[3 * (y * 240 + 60)..3 * (y * 240 + 160)].fill(255);
        f.gray[y * 240 + 60..y * 240 + 160].fill(30008);
    }
    assert_eq!(f.bar().unwrap().corrected.width_px, 100.);
    let crop = f.crop([140, 155, 55, 70]);
    assert_eq!(crop.bits, 16);
    assert_eq!(crop.gray[0], 30000);
    assert_eq!(crop.gray[150 + 5], 30008);
}
