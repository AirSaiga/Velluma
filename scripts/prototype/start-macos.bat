@echo off
chcp 65001 >nul
REM Open the standalone macOS-style Velluma prototype (no backend or Vite).
cd /d "%~dp0\..\.."
powershell -ExecutionPolicy Bypass -NoProfile -File "%~dp0start-macos.ps1" %*
