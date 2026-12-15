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
             excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "IPython", "pytest"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Liji", console=False, upx=False,
          icon=icon if sys.platform in ("darwin", "win32") else None, version=version)
collection = COLLECT(exe, a.binaries, a.datas, upx=False, name="Liji")
if sys.platform == "darwin":
    app = BUNDLE(collection, name="Liji.app", icon=icon, bundle_identifier="io.github.wu5-lin.liji",
                 version=__version__, info_plist={"CFBundleVersion": __version__,
                                                "NSHighResolutionCapable": True})
