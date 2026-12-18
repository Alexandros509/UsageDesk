Unicode true
RequestExecutionLevel user
ManifestDPIAware true
!include MUI2.nsh
!include x64.nsh
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\UsageDesk"
!define MUI_ICON "..\src\usagedesk\assets\usagedesk.ico"
!define MUI_UNICON "${MUI_ICON}"
Name "UsageDesk ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\UsageDesk"
VIProductVersion "${NUMERIC}"
VIAddVersionKey "ProductName" "UsageDesk"
VIAddVersionKey "FileDescription" "UsageDesk Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "UsageDesk contributors"
SetCompressor /SOLID lzma

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\app\UsageDesk.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Korean"
!insertmacro MUI_LANGUAGE "English"
LangString DesktopLink ${LANG_KOREAN} "바탕 화면 바로가기"
LangString DesktopLink ${LANG_ENGLISH} "Desktop shortcut"
LangString Existing ${LANG_KOREAN} "이미 설치되어 있습니다. 앱에서 업데이트하거나 기존 설치를 먼저 제거하세요."
LangString Existing ${LANG_ENGLISH} "Use the in-app updater or uninstall the existing copy first."
LangString Busy ${LANG_KOREAN} "트레이에서 UsageDesk를 종료하고 다시 시도하세요."
LangString Busy ${LANG_ENGLISH} "Quit UsageDesk from the tray and try again."
LangString Conflict ${LANG_KOREAN} "설치 위치에 app, app.previous 또는 Uninstall.exe가 있습니다. 다른 폴더를 선택하세요."
LangString Conflict ${LANG_ENGLISH} "Choose a folder without app, app.previous or Uninstall.exe."

Function .onInit
  ${IfNot} ${RunningX64}
    Abort "Windows x64 required"
  ${EndIf}
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  ${If} $0 != ""
    MessageBox MB_ICONSTOP|MB_OK "$(Existing)" /SD IDOK
    Abort
  ${EndIf}
FunctionEnd

Function .onVerifyInstDir
  ${If} ${FileExists} "$INSTDIR\app"
  ${OrIf} ${FileExists} "$INSTDIR\app.previous"
  ${OrIf} ${FileExists} "$INSTDIR\Uninstall.exe"
    Abort "$(Conflict)"
  ${EndIf}
FunctionEnd

Section "UsageDesk" Core
  SectionIn RO
  Call .onVerifyInstDir
  SetOutPath "$INSTDIR\app"
  File /r "${WORK}\UsageDesk\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "UsageDesk"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\app\UsageDesk.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  ${IfNot} ${FileExists} "$SMPROGRAMS\UsageDesk\UsageDesk.lnk"
    CreateDirectory "$SMPROGRAMS\UsageDesk"
    CreateShortcut "$SMPROGRAMS\UsageDesk\UsageDesk.lnk" "$INSTDIR\app\UsageDesk.exe"
    WriteRegDWORD HKCU "${KEY}" "Menu" 1
  ${EndIf}
SectionEnd

Section "$(DesktopLink)"
  ${IfNot} ${FileExists} "$DESKTOP\UsageDesk.lnk"
    CreateShortcut "$DESKTOP\UsageDesk.lnk" "$INSTDIR\app\UsageDesk.exe"
    WriteRegDWORD HKCU "${KEY}" "Desktop" 1
  ${EndIf}
SectionEnd

Section "Uninstall"
  ReadRegStr $0 HKCU "${KEY}" "InstallLocation"
  ${If} $0 != $INSTDIR
    Abort
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\app\UsageDesk.exe"
    ClearErrors
    FileOpen $1 "$INSTDIR\app\UsageDesk.exe" a
    IfErrors 0 +3
    MessageBox MB_ICONSTOP|MB_OK "$(Busy)" /SD IDOK
    Abort
    FileClose $1
  ${EndIf}
  ReadRegDWORD $0 HKCU "${KEY}" "Desktop"
  ${If} $0 == 1
    Delete "$DESKTOP\UsageDesk.lnk"
  ${EndIf}
  ReadRegDWORD $0 HKCU "${KEY}" "Menu"
  ${If} $0 == 1
    Delete "$SMPROGRAMS\UsageDesk\UsageDesk.lnk"
    RMDir "$SMPROGRAMS\UsageDesk"
  ${EndIf}
  StrCpy $R0 "$INSTDIR\app"
  !include "${WORK}\remove.nsh"
  RMDir "$R0"
  StrCpy $R0 "$INSTDIR\app.previous"
  ${If} ${FileExists} "$R0\.usagedesk-previous"
    Delete "$R0\.usagedesk-previous"
    !include "${WORK}\remove.nsh"
    RMDir "$R0"
  ${EndIf}
  DeleteRegKey HKCU "${KEY}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
