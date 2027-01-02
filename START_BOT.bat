@echo off
rem Bot gra w lokalnym symulatorze AutoTavern. ESC zatrzymuje, spacja wstrzymuje.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Brak srodowiska .venv w tym folderze.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m season15.app %*
if %errorlevel% equ 1 pause
if %errorlevel% equ 2 pause
