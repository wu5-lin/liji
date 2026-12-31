Unicode true
Name "Liji Next ${VERSION}"
OutFile "${DEST}\Liji-Next-v${VERSION}-Windows-x64-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Liji Next 0.11"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles

Section
  SetOutPath "$INSTDIR"
  File "${DEST}\Liji-Next\Liji-Next.exe"
  File "${DEST}\Liji-Next\LICENSE"
  File "${DEST}\Liji-Next\README.md"
  File "${DEST}\Liji-Next\THIRD-PARTY.txt"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  IfSilent done
  CreateShortcut "$SMPROGRAMS\Liji Next 0.11.lnk" "$INSTDIR\Liji-Next.exe"
  done:
SectionEnd

Section "Uninstall"
  IfSilent files
  Delete "$SMPROGRAMS\Liji Next 0.11.lnk"
  files:
  Delete "$INSTDIR\Liji-Next.exe"
  Delete "$INSTDIR\LICENSE"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\THIRD-PARTY.txt"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
