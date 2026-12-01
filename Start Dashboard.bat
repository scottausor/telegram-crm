@echo off
title CRM Dashboard
if not exist "%~dp0run_web.ps1" (
  echo.
  echo Please extract the whole ZIP to a real folder first -- for example your
  echo Documents folder -- then run this file from there.
  echo.
  pause
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_web.ps1"
if %errorlevel% neq 0 (
  echo.
  echo If the message above says running scripts is disabled on this system,
  echo your PC's security policy is blocking it -- ask whoever manages this
  echo computer to allow PowerShell scripts.
  echo.
  pause
)
