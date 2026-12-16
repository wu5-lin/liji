Unicode True
!include "MUI2.nsh"
Name "Liji ${VERSION}"
OutFile "${ROOT}\dist\packages\${NAME}-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Liji"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
Icon "${ROOT}\build\Liji.ico"
UninstallIcon "${ROOT}\build\Liji.ico"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Liji"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "FileDescription" "Liji desktop setup"
VIAddVersionKey "LegalCopyright" "wu5-lin"

!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Liji.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "Liji"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "${ROOT}\dist\Liji\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Liji.lnk" "$INSTDIR\Liji.exe"
  CreateShortcut "$DESKTOP\Liji.lnk" "$INSTDIR\Liji.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liji" "DisplayName" "Liji"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liji" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liji" "DisplayIcon" "$INSTDIR\Liji.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liji" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  StrCmp "$INSTDIR" "$LOCALAPPDATA\Programs\Liji" +2
  Abort
  Delete "$SMPROGRAMS\Liji.lnk"
  Delete "$DESKTOP\Liji.lnk"
  Delete "$INSTDIR\Liji.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir /r "$INSTDIR\_internal"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Liji"
SectionEnd
