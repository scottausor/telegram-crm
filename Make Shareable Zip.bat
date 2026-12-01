@echo off
title Make Shareable Zip
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Make Shareable Zip.ps1"
if %errorlevel% neq 0 pause
