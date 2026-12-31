use super::locale;
use std::{
    fs,
    path::{Path, PathBuf},
};
#[derive(Default, serde::Serialize, serde::Deserialize)]
#[serde(default)]
pub(super) struct Preferences {
    pub english: bool,
    pub dark: bool,
}
thread_local! {static PATH:std::cell::RefCell<Option<PathBuf>>=const{std::cell::RefCell::new(None)};}
fn root() -> Option<PathBuf> {
    let var = |k: &str| {
        std::env::var_os(k)
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
    };
    if cfg!(windows) {
        var("APPDATA")
    } else if cfg!(target_os = "macos") {
        var("HOME").map(|p| p.join("Library/Application Support"))
    } else {
        var("XDG_CONFIG_HOME").or_else(|| var("HOME").map(|p| p.join(".config")))
    }
}
pub(super) fn load(smoke: Option<&Path>) -> Preferences {
    let path = smoke
        .map(PathBuf::from)
        .or_else(|| root().map(|p| p.join("Liji Next")))
        .map(|p| p.join("preferences.json"));
    PATH.set(path.clone());
    path.and_then(|p| fs::File::open(p).ok())
        .and_then(|f| serde_json::from_reader(std::io::Read::take(f, 4096)).ok())
        .unwrap_or_default()
}
pub(super) fn store() -> Result<(), String> {
    let p = PATH
        .with_borrow(Clone::clone)
        .ok_or("Missing configuration directory")?;
    fs::create_dir_all(p.parent().unwrap()).map_err(|e| e.to_string())?;
    let settings = Preferences {
        english: locale::english(),
        dark: locale::dark(),
    };
    liji_project::atomic(&p, |f| {
        serde_json::to_writer(f, &settings).map_err(std::io::Error::other)
    })
}
