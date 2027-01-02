@echo off
rem Bot gra w lokalnym symulatorze AutoTavern. ESC zatrzymuje, spacja wstrzymuje.
rem Uzywa gotowych wag z repozytorium, trening nie jest potrzebny.
cd /d "%~dp0"
set "WAGI=season15\weights\agent_weights.pt"
if not exist ".venv\Scripts\python.exe" (
  echo Brak srodowiska .venv. Instrukcja instalacji: season15\README.md
  pause
  exit /b 1
)
if not exist "%WAGI%" (
  echo Brak pliku z wagami modelu: %WAGI%
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m season15.app --model "%WAGI%" %*
set "KOD=%errorlevel%"
if "%KOD%"=="1" pause
if "%KOD%"=="2" pause
exit /b %KOD%
