# liji · SEM particle analysis and 2D image measurement

[Project website](https://lw.jalen.ccwu.cc/liji/en/) · [Code signing policy](CODE_SIGNING.md) · [Privacy](PRIVACY.md) · [Security](SECURITY.md) · [Contribute](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Support](SUPPORT.md)

[Download desktop app](https://github.com/wu5-lin/liji/releases/latest) · [简体中文](README.zh-CN.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE) · [Report an issue](https://github.com/wu5-lin/liji/issues)

## Liji Next v1.4.0 · Stable Rust desktop app

[Download v1.4.0](https://github.com/wu5-lin/liji/releases/tag/v1.4.0) · [User guide](rust/README.md) · [Rust changelog](rust/CHANGELOG.md)

Calibrate SEM panels, measure regions and geometry, review particle and grain segmentation, trace film thickness and compare sample groups offline. Includes bilingual controls, light and dark themes and HTML reports. Choose Setup.exe or the portable ZIP on Windows x64, or the matching arm64 or x64 archive on macOS and Linux. Windows builds are unsigned and macOS builds are not notarized.

Save once to enable draft recovery. Keep your originals, save imported projects as new .lijn files and verify calibration, edits and field selection.

New in 1.4.0 — segmentation recommendations, automatic multilayer profiles, grouping grades, radial distribution and reliability checks. [v1.3.0](https://github.com/wu5-lin/liji/releases/tag/v1.3.0)

## Python v0.8.0 · Legacy guide

**liji** measures particle size, local area fraction and feature width in scanning electron microscope (SEM) images on your computer. You can review particle outlines in a desktop window, process a folder from the command line, or analyze individual panels in a composite figure.

For each detected particle, liji measures the diameter of a circle with the same projected area. It exports the measurements, segmentation labels and annotated images together so you can check which particles contributed to each distribution.

## Desktop app

Download the [Python v0.8.0 release](https://github.com/wu5-lin/liji/releases/tag/v0.8.0). No separate Python installation is needed.

| Platform | Download | Launch |
| --- | --- | --- |
| Windows x64 | `Windows-x64-Setup.exe` or `Windows-x64-portable.zip` | Run the installer or extract the entire ZIP and open `Liji.exe`. Keep the adjacent `_internal` folder. |
| macOS | `macOS-arm64.zip` for Apple silicon or `macOS-x64.zip` for Intel | Extract the ZIP and open `Liji.app`. |
| Linux | `Linux-x64.tar.gz` or `Linux-arm64.tar.gz` | Extract the folder and launch `Liji`. Builds target Ubuntu 22.04 x64 and 24.04 ARM64. |

The Windows and macOS builds have no commercial signing certificate or Apple notarization. System policies may warn or block launch. The release includes SHA-256 checksums.

![English desktop preview on a synthetic grain test image](docs/desktop-en.png)

1. Drag an image or a folder into Liji. For a composite figure with a separate bar in each panel, choose **Multi-panel** and specify the physical length common to the bars.
2. Enter your measured µm/px or select **Detect bar** or **Mark ends**. Check the highlighted line and enter the printed length. A folder uses one shared calibration.
3. Choose **Preview image**. Switch between **Original** and **Outlines**, zoom with the wheel or the **− / +** buttons, and drag to pan. Click an outlined particle to exclude it. **Undo** restores it. On wider windows, hover over the size distribution to see the diameter range and particle count in each bin. The histogram and percentiles reflect the particles currently included. After adjusting the filters, preview again.
4. Choose **Analyze and export**, then **Show results**. Each run creates a new timestamped subfolder of `Liji-results/` beside the input or in your chosen destination. CSV headers record the version and build revision.

## Reuse settings and compare samples

1. Open a folder of images with the **same pixel size**, or open a composite in Multi-panel mode for separate calibration. Confirm the scale and preview outlines.
2. Under **Particles → Batch**, save a `.lijit` template. Load it on another dataset to reuse diameter limits, offset, polarity, watershed, adaptive threshold, edge filtering and sensitivity. Check scale separately. Existing manual edits block changes to segmentation.
3. Choose **Compare samples**, select rows with Shift or Ctrl (Command on Mac), enter a name and click **Assign**. Repeat for 2–40 groups. Use **Compare and export** to open the summary. Clear all and apply to return to ordinary export. Save a project to retain assignments.

`sample_members.csv` lists included, unassigned and empty images with scale, count and D50. Unassigned images are still analyzed. `sample_comparison.csv` maps group IDs to names, field counts, particle counts, D10/D50/D90, mean, sample SD and CV. Each retained particle has equal weight, so fields with more particles contribute more. These descriptive statistics do not test differences between independent specimens. Avoid overlapping fields.

The PNG and PDF curves show the percentage of retained particles at or below each diameter. A group with no retained particles has blank statistics. With fewer than two populated groups only the comparison tables are produced. If all images are empty the run produces no output.

## Save and resume an experiment

Choose **Project → Save project** (Ctrl+S) next to your source image or folder. After the first save, Liji writes completed work into a draft in the same `.liji` file. Finish drawing or press Esc before saving. The project menu also lets you restore the manual save or review the previous saved revision. Use **Save as** for a separate copy.

Drag the project into Liji or choose **Open project**. Keep the original images and filenames. The file contains settings, measurements, ROI history and particle edits without embedding the source images. If moved, locate the originals when prompted. Liji checks the pixel hashes, panel bounds and image order before loading. Preview again to recalculate the segmentation. Keep exported results separately.

## Check measurements

1. Set the scale. Under **Measure → Length**, measure a separate reference of known length. Open **Checks** next to Scale and enter the reference length in µm, nm or mm. The last length records the signed difference (measured minus reference) and percentage in `measurements.csv`. This leaves the scale unchanged.
2. If calibration data are available, enter relative uncertainty in percent for this image. Use k = 1 for standard uncertainty or the supplied coverage factor for expanded uncertainty. Leave the field blank if unknown. With fixed contours, the relative standard contribution is `percent / (100 × k)` for length or D50 and twice that for area to first order. Angles and area fractions are independent of a uniform scale. These contributions exclude segmentation and other sources of error.
3. Particle exports include `measurement_quality.csv`. Optionally recompute count and D50 one offset step either side of the global threshold. Adaptive or manually edited images are flagged and skipped for this check. For ROI, hover over the area fraction or open `roi.csv` to compare adjacent thresholds. These comparisons describe sensitivity. Sample standard deviation describes particle spread and requires at least two particles.

## Analyze a region of interest

In mixed folders, 8-bit and 16-bit images keep separate threshold settings. Each depth starts in automatic mode in a fresh session. A manual threshold applies to images of the same depth. Save the project to retain both settings. If the title bar reports an auto-save failure, use **Project → Save as** to preserve a copy.

![Polygon ROI on a synthetic test image. Teal marks the target pixels.](docs/roi-en.png)

1. Choose **ROI**. Use the whole image, click opposite corners for a rectangle or mark vertices in order and close the polygon. Each image keeps a separate selection. Drawing a new one replaces its exclusions. Undo reverses the last edit and Esc cancels unfinished input.
2. Use **Exclude** to mask labels and scale bars. Multiple boxes may overlap. Multi-panel mode can also exclude the top 16% and the scale-bar annotation rectangle in each panel. Check this mask against the image.
3. Choose **Preview ROI** and inspect the teal overlay against the original. Otsu uses only valid pixels. For a uniform field, choose a manual threshold. Light targets have gray level > threshold. Dark targets have gray level ≤ threshold.
4. **Export current ROI** saves the preview to a new `Liji-results/<timestamp>-ROI/` folder. Export each result you want to keep before moving on. Preview again after changes.

Area fraction is 100 × target pixels / valid pixels. Pixel centres are sampled on the original grid with half-open scanlines (left and top included). No blurring, hole filling or watershed is applied. Ordinary RGB input is converted to 8-bit gray. Single-channel unsigned 16-bit PNG/TIFF samples retain their original values for ROI analysis. The display is stretched separately. Convert signed or floating-point data to an explicit unsigned intensity range before import.

Calibration is optional. Physical area equals pixel count times the squared scale. Objects intersecting a boundary contribute only their pixels inside the valid region. Size percentiles use complete eight-connected components only. Connected objects count as one, independent of the particle tab's filters. Check the overlay and threshold sensitivity before interpreting a 2D area fraction.

- `roi.csv` records source hash, selection, exclusions, threshold, pixel counts, areas, diameter percentiles and target counts at ±1 gray level (clamped).
- `components.csv` contains per-component area and a boundary flag. Truncated diameters are blank.
- Count white pixels in `target.png` and divide by white pixels in `valid.png` to reproduce the fraction. Inspect `overlay.png` for alignment.

## Correct particle outlines

![Synthetic fixture with a split pair in the centre and a new outline in progress at bottom right.](docs/edits-en.png)

Choose **Particles → Preview image → Outlines** and zoom in. Use the toolbar below the image.

| Tool | Steps |
|---|---|
| Exclude | Click inside a particle to exclude its exact label from the statistics. |
| Split | Pick a fused particle, then click both ends of a straight cut outside its boundary. The cut must yield two connected parts. |
| Merge | Pick two neighbours. A one-pixel watershed gap is allowed and remains empty. The combined area is the sum of both areas. |
| Redraw | Pick a particle, trace its new outline and click **Close**. Keep some overlap with the original. |
| Add | Trace a missed particle with three or more vertices and click **Close**. Both polygon tools count pixel centres and reject overlaps with other labels or masked panel annotations. |

**Ctrl+Z** undoes the last point or edit on this image. **Esc** cancels unfinished input. Save a project to keep edits for each image. Shared segmentation settings are locked until all edits are undone or cleared. Calibration and filters remain adjustable. Filters can hide edited particles.

**Analyze and export** verifies the original label map before replaying edits. The CSV header records ordered operations, IDs and image or panel coordinates in `particle_edits_xy`. The first click selects the target for Split and Redraw. NPZ stores the corrected `labels` and retained `keep_ids`. Images without retained particles are skipped. Review against the unchanged source and save or export before opening another dataset.

## Crack width, coating thickness and fibre diameter

![Parallel sections on a synthetic fibre fixture. Values are for demonstration only.](docs/width-en.png)

1. Choose **Measure → Width**. Click flat background on either side of one bright or dark band. Cross at a right angle and place the midpoint inside the band. Allow at least 8 px in total and over 2 px of background at each end.
2. The default is five parallel lines spaced 4 px apart. Choose 1, 3, 5, 7 or 9 lines and set the spacing for the next group. Try one line on a curved feature. Calibration converts pixels to µm.
3. Check the detected edges. Gold marks the centre span, teal marks other accepted spans and red dashes show rejected lines. Click a width record to view its centre trace. Hover for individual widths, exclusions and sample standard deviation. Undo and repeat if the edges miss the intended boundaries.
4. **Export CSV** writes the arithmetic mean of accepted widths, counts and sample standard deviation to `measurements.csv`. Standard deviation stays blank for one accepted line. Join `width_profiles.csv` by source, panel and ID for the search lines, crossings, intensities, thresholds and widths. Rejected lines have a reason and no width.

Pixel centres start at (0.5, 0.5). Bilinear sampling at intervals of at most 0.25 px preserves native unsigned 16-bit grayscale input. The target reference is the median within 0.5 px of the midpoint. Each background uses the median within 2 px of its endpoint. Each edge is a linearly interpolated crossing halfway between the target and its own background level. Each side needs at least four native gray levels of contrast and at least four times its background standard deviation.

An invalid centre line gives no measurement. Out-of-image lines, ambiguous crossings and widths below 2 px are rejected. Other lines must match the centre polarity. Interpolation adds no optical resolution. Tilt, blur, texture and overlap can bias the projected width. Only interpret it as thickness or diameter with appropriate section geometry. Sample variation across lines does not quantify instrument uncertainty. Validate against an independent known dimension.

## Measure a feature by hand

Choose **Measure** to work directly on an image without particle segmentation. Use **Length** for two endpoints, **Angle** for three points with the vertex second, or **Area** to trace a boundary in order and click **Close polygon**. Undo removes the last point or completed measurement. Esc cancels an unfinished shape.

![Geometry tools on the synthetic test fixture](docs/measure-en.png)

With an empty calibration field, length and area use px and px². Setting or correcting the scale recalculates readings in µm and µm². Angles are in degrees. Only group images that share a scale into a folder. Multi-panel images use each panel’s detected scale.

**Export CSV** saves completed measurements across the open images to a new `Liji-results/<timestamp>/measurements.csv`. It records the source hash, image dimensions, panel bounds, original (x, y) points, raw readings, scale, units and build version. The origin is the top left of the image or cropped panel, with x increasing right and y down. Export before opening a different dataset.

For measurements such as coating thickness, pore cross-sectional area or track spacing, use a reference in the same plane, equal x/y pixel pitch and an undistorted view. Verify against a separate known dimension. Zoom helps place points but adds no resolution. These are 2D projections. No depth or volume is inferred.

## Install from source

Use Python 3.12 and a fresh virtual environment. The desktop app uses PySide6 and offers English and Chinese. The legacy command-line prompts and plots may contain Chinese text.

```sh
git clone https://github.com/wu5-lin/liji.git
cd liji
python -m venv .venv
```

Activate the environment in **Windows PowerShell** with `.\.venv\Scripts\Activate.ps1` or in a **Linux shell** with `source .venv/bin/activate`. Then install the pinned dependencies.

```sh
python -m pip install -r requirements.txt
python core/desktop.py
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

The command-line tools write single-image and folder exports to `NP-SAM_results/` beside the input. Composite figures use `<name>_figure_results/`.

| Output | Contents |
| --- | --- |
| `data/*.csv` | One row per retained particle, with calibration, source image hash, Git revision and processing settings in the header |
| `data/*.npz` | Segmentation labels and retained particle IDs |
| `original/`, `overlay/`, `histogram/` | Grayscale inputs, particle outlines and size distributions |
| `summary_stats.csv` | Per-image counts, D10, D50, D90, mean, standard deviation and other statistics for a batch |

A full legacy batch run replaces matching outputs. Back up earlier versions before rerunning if you need them. The desktop app uses separate run directories.

## Test and contribute

```sh
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

The tests use synthetic images and temporary directories. They cover segmentation, scale calibration, export recovery and agreement between CSV rows and segmentation labels.

[Open an issue](https://github.com/wu5-lin/liji/issues) with your operating system, Python version, reproduction steps and expected result. Before sharing files, remove private paths from CSV headers and use only images you have permission to publish.

## License

The project code is available under the [MIT license](LICENSE). See [third-party notices](tools/THIRD_PARTY.md) for bundled libraries and [release instructions](docs/RELEASING.md) for maintainers.
