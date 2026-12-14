# liji · Particle size analysis for SEM images

[简体中文](README.zh-CN.md) · [MIT license](LICENSE) · [Tests](https://github.com/wu5-lin/liji/actions/workflows/test.yml) · [Report an issue](https://github.com/wu5-lin/liji/issues)

**liji** measures particle sizes in scanning electron microscope (SEM) images on your computer. You can review particle outlines in a desktop window, process a folder from the command line, or analyze individual panels in a composite figure.

For each detected particle, liji measures the diameter of a circle with the same projected area. It exports the measurements, segmentation labels and annotated images together so you can check which particles contributed to each distribution.

## Install

Use Python 3.12. The [test workflow](.github/workflows/test.yml) runs on Windows and Ubuntu. The desktop interface uses PyQt6. Interface labels and most console messages are in Chinese.

```sh
git clone https://github.com/wu5-lin/liji.git
cd liji
python -m venv .venv
```

Activate the environment in **Windows PowerShell** with `.\.venv\Scripts\Activate.ps1` or in a **Linux shell** with `source .venv/bin/activate`. Then install the pinned dependencies.

```sh
python -m pip install -r requirements.txt
```

## Try a sample

The repository includes a [synthetic grain generator](tests/synth_grain.py) for regression testing. Run these commands from the repository root to create a test image and analyze it without opening a window.

```sh
python -c "from pathlib import Path; from runpy import run_path; from PIL import Image; Path('demo').mkdir(exist_ok=True); Image.fromarray(run_path('tests/synth_grain.py')['generate']()[0]).save('demo/grains.png')"
python core/particle_analysis_cv.py demo/grains.png --batch --scaling 0.025 --no-watershed
```

Open `demo/NP-SAM_results/overlay/grains.png` to inspect the detected outlines. The corresponding measurements are in `demo/NP-SAM_results/data/grains.csv`. The value **0.025 µm/px** comes from the test generator and applies only to this synthetic image.

## Analyze your own images

### 1. Calibrate the pixel size

Read the physical length printed next to the scale bar. For a bar labeled **20 µm**, run the following command with your own image path.

```sh
python core/select_scalebar.py sample.tif --length 20 --auto
```

Check the detected bar width and the reported `SCALING` value in µm/px. If detection fails, omit `--auto` and drag from one end of the bar to the other. Recalibrate after resizing an image.

### 2. Choose a workflow

Replace `0.187` below with the **measured µm/px** for your images. Use a common scale for a folder only when the images share the same calibration.

| Task | Command |
| --- | --- |
| Analyze one image without a window | `python core/particle_analysis_cv.py sample.tif --batch --scaling 0.187` |
| Review a folder and click to exclude false detections | `python core/batch_analyze_gui.py images --scaling 0.187 --max-d 20` |
| Process a folder and export a summary | `python core/batch_analyze.py images --scaling 0.187 --max-d 20 --cols 2` |
| Calibrate each panel of a composite with 20 µm bars | `python core/figure_panels.py figure.png --bar-length 20` |

The default segmentation uses a global Otsu threshold with hysteresis and a watershed step for large connected regions. For folder analysis, try `--adaptive` for uneven lighting or `--invert` for dark particles on a bright background. Use `--no-watershed` if the overlay shows individual grains being split.

### 3. Check the results

Inspect the overlay before interpreting the size distribution. By default, the size filter keeps diameters from 0.5 to 20 µm and excludes particles touching the image boundary. Adjust `--min-d`, `--max-d` and `--keep-border` to match your measurement protocol.

Single-image and folder exports go to `NP-SAM_results/` beside the input. Composite figures use `<name>_figure_results/`.

| Output | Contents |
| --- | --- |
| `data/*.csv` | One row per retained particle, with calibration, source image hash, Git revision and processing settings in the header |
| `data/*.npz` | Segmentation labels and retained particle IDs |
| `original/`, `overlay/`, `histogram/` | Grayscale inputs, particle outlines and size distributions |
| `summary_stats.csv` | Per-image counts, D10, D50, D90, mean, standard deviation and other statistics for a batch |

A full batch run replaces matching outputs. Back up earlier versions before rerunning if you need them. Exporting a single image from the batch interface leaves the batch summary unchanged.

## Test and contribute

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

The tests use synthetic images and temporary directories. They cover segmentation, scale calibration, export recovery and agreement between CSV rows and segmentation labels.

[Open an issue](https://github.com/wu5-lin/liji/issues) with your operating system, Python version, reproduction steps and expected result. Before sharing files, remove private paths from CSV headers and use only images you have permission to publish.

## License

The project code is available under the [MIT license](LICENSE). Third-party dependencies retain their own licenses. Review [Riverbank's PyQt licensing information](https://riverbankcomputing.com/software) before distributing a packaged desktop application.
