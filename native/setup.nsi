Unicode true
!include "MUI2.nsh"
!define APP "MikroTik HotSpot Manager"
!define ID "HotSpotManagerV2"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${ID}"
Name "${APP} 2.0.0-rc.2"
OutFile "release\MikroTik-HotSpot-Manager-2.0.0-rc.2-x64-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\${ID}"
RequestExecutionLevel user
SetCompressor lzma
Icon "hotspot.ico"
UninstallIcon "hotspot.ico"
VIProductVersion "2.0.0.2"
VIAddVersionKey /LANG=1033 "ProductName" "${APP}"
VIAddVersionKey /LANG=1033 "FileDescription" "${APP} Setup"
VIAddVersionKey /LANG=1033 "FileVersion" "2.0.0-rc.2"
VIAddVersionKey /LANG=1033 "ProductVersion" "2.0.0-rc.2"
VIAddVersionKey /LANG=1033 "LegalCopyright" "HotSpot Manager contributors"
!define MUI_ICON "hotspot.ico"
!define MUI_UNICON "hotspot.ico"
!define MUI_LANGDLL_REGISTRY_ROOT "HKCU"
!define MUI_LANGDLL_REGISTRY_KEY "Software\${ID}"
!define MUI_LANGDLL_REGISTRY_VALUENAME "Language"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "Farsi"
LangString DesktopLink ${LANG_ENGLISH} "Desktop shortcut"
LangString DesktopLink ${LANG_FARSI} "میانبر روی میز کار"
Function .onInit
  SetRegView 64
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${ID}"
  IfSilent +2
  Call ChooseLanguage
FunctionEnd
Function ChooseLanguage
  !insertmacro MUI_LANGDLL_DISPLAY
FunctionEnd
Function un.onInit
  SetRegView 64
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd
Section "${APP}"
  SectionIn RO
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "dist\HotSpotManager\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\HotSpotManager.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "2.0.0-rc.2"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\HotSpotManager.exe"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd
Section /o "$(DesktopLink)"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\HotSpotManager.exe"
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  !include "remove.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
