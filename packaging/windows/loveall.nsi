; LoveAll Tiny NSIS Windows Installer (builds LoveAll-Setup-1.0.0.exe)
!include "MUI2.nsh"

Name "LoveAll 1.0.0"
OutFile "..\..\dist\LoveAll-Setup-1.0.0.exe"
InstallDir "$LOCALAPPDATA\Programs\LoveAll"
RequestExecutionLevel user
SetCompressor /SOLID lzma

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\LoveAll.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "LoveAll Core"
  SetOutPath "$INSTDIR"
  File "..\..\dist\LoveAll.exe"
  File "..\..\dist\loveall-extension-chromium-1.0.0.zip"
  File "..\..\dist\loveall-extension-firefox-1.0.0.xpi"
  File "..\..\README.md"
  CreateDirectory "$SMPROGRAMS\LoveAll"
  CreateShortCut "$SMPROGRAMS\LoveAll\LoveAll.lnk" "$INSTDIR\LoveAll.exe"
  CreateShortCut "$SMPROGRAMS\LoveAll\Uninstall LoveAll.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortCut "$DESKTOP\LoveAll.lnk" "$INSTDIR\LoveAll.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LoveAll" "DisplayName" "LoveAll"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LoveAll" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LoveAll" "DisplayVersion" "1.0.0"
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\LoveAll.exe"
  Delete "$INSTDIR\loveall-extension-chromium-1.0.0.zip"
  Delete "$INSTDIR\loveall-extension-firefox-1.0.0.xpi"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\Uninstall.exe"
  Delete "$DESKTOP\LoveAll.lnk"
  RMDir /r "$SMPROGRAMS\LoveAll"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\LoveAll"
SectionEnd
