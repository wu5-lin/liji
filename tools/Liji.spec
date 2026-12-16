# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

root = Path(SPECPATH).parent
work = root / "build"
sys.path.insert(0, str(root / "core"))
from liji_version import __version__

version = None
icon = str(work / ("Liji.ico" if sys.platform == "win32" else "Liji.icns" if sys.platform == "darwin" else "Liji.png"))
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (VSVersionInfo, FixedFileInfo, StringFileInfo,
                                                    StringTable, StringStruct, VarFileInfo, VarStruct)
    number = tuple(map(int, __version__.split("."))) + (0,)
    fields = {"ProductName": "Liji", "FileDescription": "Liji SEM particle analysis",
              "FileVersion": __version__, "ProductVersion": __version__, "OriginalFilename": "Liji.exe"}
    version = VSVersionInfo(ffi=FixedFileInfo(filevers=number, prodvers=number, fileType=1),
        kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in fields.items()])]),
              VarFileInfo([VarStruct("Translation", [1033, 1200])])])

a = Analysis([str(root / "core" / "desktop.py")], pathex=[str(root / "core")],
             datas=[(str(work / "resources"), ".")],
             hiddenimports=["matplotlib.backends.backend_pdf", "skimage.measure._regionprops",
                            "skimage.measure._label", "skimage.feature.peak"],
             hooksconfig={"matplotlib": {"backends": ["Agg", "PDF"]}},
             excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "IPython", "pytest",
                       "PIL.AvifImagePlugin", "PIL._avif",
                       # Morphology loads draw and filters._rank_order at runtime.
                       "skimage.restoration", "skimage.filters.rank", "skimage.transform",
                       "skimage.metrics", "skimage.io"])

# The desktop uses a raster QWidget viewport and processes still images only.
# Keep Qt's platform plugins, OpenCV's image codecs and the scientific stack.
def desktop_file(entry):
    path = Path(entry[0].replace("\\", "/"))
    if path.match("cv2/opencv_videoio_ffmpeg*.dll") or path.match("PySide6/opengl32sw.dll"):
        return False
    if path.match("PySide6/translations/*.qm"):
        return path.stem.startswith(("qt_zh", "qt_en", "qtbase_zh", "qtbase_en"))
    if "matplotlib/mpl-data/sample_data/" in path.as_posix():
        return False
    # The Windows viewport uses the standard raster platform. Pillow decodes
    # input, and Qt receives RGB buffers directly, including for JPEG and TIFF.
    if sys.platform == "win32" and (
        path.match("PySide6/plugins/platforms/qdirect2d.dll") or
        (path.match("PySide6/plugins/imageformats/*.dll") and
         path.stem.lower() in {"qjpeg", "qtga", "qtiff", "qwbmp", "qwebp"})
    ):
        return False
    # This application opens web links in the system browser. No Qt TLS backend.
    if sys.platform == "win32" and (path.match("PySide6/plugins/tls/*.dll")
                                    or path.name.lower() in {"libssl-3.dll", "libcrypto-3.dll"}):
        return False
    return True


a.binaries = [item for item in a.binaries if desktop_file(item)]
a.datas = [item for item in a.datas if desktop_file(item)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Liji", console=False, upx=False,
          icon=icon if sys.platform in ("darwin", "win32") else None, version=version)
collection = COLLECT(exe, a.binaries, a.datas, upx=False, name="Liji")
if sys.platform == "darwin":
    app = BUNDLE(collection, name="Liji.app", icon=icon, bundle_identifier="io.github.wu5-lin.liji",
                 version=__version__, info_plist={"CFBundleVersion": __version__,
                                                "NSHighResolutionCapable": True})
