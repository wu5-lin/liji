Unicode true
Name "Liji Rust Lab ${VERSION}"
OutFile "${DEST}\Liji-Rust-Lab-v${VERSION}-Windows-x64-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Liji Rust Lab"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section
  SetOutPath "$INSTDIR"
  File "${DEST}\Liji-Rust-Lab\Liji-Rust-Lab.exe"
  File "${DEST}\Liji-Rust-Lab\LICENSE"
  File "${DEST}\Liji-Rust-Lab\README.md"
  File "${DEST}\Liji-Rust-Lab\THIRD-PARTY.txt"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfSilent done
  CreateShortcut "$SMPROGRAMS\Liji Rust Lab.lnk" "$INSTDIR\Liji-Rust-Lab.exe"
  done:
SectionEnd

Section "Uninstall"
  IfSilent files
  Delete "$SMPROGRAMS\Liji Rust Lab.lnk"
  files:
  Delete "$INSTDIR\Liji-Rust-Lab.exe"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\THIRD-PARTY.txt"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
