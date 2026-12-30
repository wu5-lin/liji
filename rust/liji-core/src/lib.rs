pub mod panels;
use std::path::Path;
#[derive(Clone)]
pub struct Frame {
    pub w: usize,
    pub h: usize,
    pub gray: Vec<u16>,
    pub rgb: Vec<u8>,
    pub bits: u8,
}
impl Frame {
    pub fn load(path: &Path) -> Result<Self, String> {
        let reader = image::ImageReader::open(path).map_err(|e| e.to_string())?;
        let (w, h) = reader.into_dimensions().map_err(|e| e.to_string())?;
        if w == 0 || h == 0 || u64::from(w) * u64::from(h) > 64_000_000 {
            return Err("image too large or empty".into());
        }
        let img = image::open(path).map_err(|e| e.to_string())?;
        Self::from_image(img, w, h)
    }
    pub fn from_png(bytes: &[u8]) -> Result<Self, String> {
        let (w, h) =
            image::ImageReader::with_format(std::io::Cursor::new(bytes), image::ImageFormat::Png)
                .into_dimensions()
                .map_err(|e| e.to_string())?;
        if w == 0 || h == 0 || u64::from(w) * u64::from(h) > 64_000_000 {
            return Err("图像尺寸无效".into());
        }
        let img = image::load_from_memory_with_format(bytes, image::ImageFormat::Png)
            .map_err(|e| e.to_string())?;
        Self::from_image(img, w, h)
    }
    fn from_image(img: image::DynamicImage, w: u32, h: u32) -> Result<Self, String> {
        if img.width() != w || img.height() != h {
            return Err("image changed".into());
        }
        let (w, h) = (w as usize, h as usize);
        if let image::DynamicImage::ImageLuma16(buffer) = img {
            let gray = buffer.into_raw();
            let lo = *gray.iter().min().unwrap() as f64;
            let hi = *gray.iter().max().unwrap() as f64;
            let mut rgb = Vec::with_capacity(3 * w * h);
            for &v in &gray {
                let x = ((v as f64 - lo) * 255. / (hi - lo).max(1.)).round_ties_even() as u8;
                rgb.extend_from_slice(&[x, x, x]);
            }
            Ok(Self {
                w,
                h,
                gray,
                rgb,
                bits: 16,
            })
        } else {
            if !matches!(
                img.color(),
                image::ColorType::Rgb8
                    | image::ColorType::Rgba8
                    | image::ColorType::L8
                    | image::ColorType::La8
            ) {
                return Err("Use unsigned 8-bit or 16-bit grayscale".into());
            }
            let rgb = img.into_rgb8().into_raw();
            // OpenCV RGB2GRAY 15-bit integer coefficients.
            let gray = rgb
                .as_chunks::<3>()
                .0
                .iter()
                .map(|v| {
                    ((v[0] as u32 * 9798 + v[1] as u32 * 19235 + v[2] as u32 * 3735 + 16384) >> 15)
                        as u16
                })
                .collect();
            Ok(Self {
                w,
                h,
                gray,
                rgb,
                bits: 8,
            })
        }
    }
}
