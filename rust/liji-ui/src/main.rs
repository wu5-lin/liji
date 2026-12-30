#![cfg_attr(not(test), windows_subsystem = "windows")]
mod bench;
use liji_core::panels;
use liji_measure::{geometry, roi};
use liji_particle::{particles, revise};
use liji_report as charts;
mod ui;

fn main() -> eframe::Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    if args.get(1).is_some_and(|a| a == "--panels") {
        if args.len() != 5
            || bench::panels(
                std::path::Path::new(&args[2]),
                std::path::Path::new(&args[3]),
                args[4].to_string_lossy().parse().unwrap_or_default(),
            )
            .is_err()
        {
            std::process::exit(2)
        }
        return Ok(());
    }
    if args.get(1).is_some_and(|a| a == "--bench") {
        if args.len() != 3 || bench::run(std::path::Path::new(&args[2])).is_err() {
            std::process::exit(2)
        }
        return Ok(());
    }
    ui::start(args.get(1).map(std::path::PathBuf::from))
}
