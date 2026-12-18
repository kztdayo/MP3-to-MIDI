@echo off
cd /d "%~dp0"

set PY=python
%PY% --version >nul 2>nul || set PY=py
%PY% --version >nul 2>nul || (echo Python was not found. Install Python from python.org and check Add python.exe to PATH. & pause & exit /b 1)

for %%F in (main.py cli.py i18n.py strings.py icon.ico requirements.txt) do if not exist %%F (echo %%F was not found in this folder. & pause & exit /b 1)

echo [1/3] Installing / updating packages...
%PY% -m pip install -r requirements.txt || (echo Package install failed. & pause & exit /b 1)
rem basic-pitch is installed without dependencies (it pulls TensorFlow, which is not available for new Python versions).
%PY% -m pip install --no-deps basic-pitch==0.4.0 || (echo basic-pitch install failed. & pause & exit /b 1)

echo [2/3] Locating the basic-pitch model...
set BP=
for /f "delims=" %%i in ('%PY% -c "import os,basic_pitch;print(os.path.dirname(basic_pitch.__file__))" 2^>nul') do set "BP=%%i"
if not defined BP (echo basic-pitch could not be imported. & pause & exit /b 1)
if not exist "%BP%\saved_models\icassp_2022\nmp.onnx" (echo nmp.onnx was not found in basic-pitch. & pause & exit /b 1)

echo [3/3] Building MP3toMIDI.exe...
%PY% -m PyInstaller --onefile --noconsole --clean --name MP3toMIDI --icon icon.ico --add-data "icon.ico;." --add-data "%BP%\saved_models\icassp_2022\nmp.onnx;basic_pitch\saved_models\icassp_2022" --collect-all imageio_ffmpeg --collect-all librosa --collect-all resampy --collect-all pretty_midi --hidden-import=onnxruntime main.py || (echo Build failed. See the messages above. & pause & exit /b 1)

if not exist dist\MP3toMIDI.exe (echo MP3toMIDI.exe was not created. & pause & exit /b 1)

set "OUT=%~dp0dist\MP3toMIDI.exe"
echo.
echo Done: %OUT%
echo.

powershell -NoProfile -Command "Write-Host 'Create a desktop shortcut?  ' -NoNewline; Write-Host '[Y] Yes' -ForegroundColor Green -NoNewline; Write-Host '  ' -NoNewline; Write-Host '[N] No' -ForegroundColor Red"
choice /c YN /n >nul
if errorlevel 2 goto ask_launch
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'MP3toMIDI.lnk')); $s.TargetPath=$env:OUT; $s.WorkingDirectory=(Split-Path $env:OUT); $s.IconLocation=$env:OUT; $s.Save()" && echo Shortcut created on the desktop. || echo Failed to create the shortcut.

:ask_launch
echo.
powershell -NoProfile -Command "Write-Host 'Launch MP3toMIDI now?  ' -NoNewline; Write-Host '[Y] Yes' -ForegroundColor Green -NoNewline; Write-Host '  ' -NoNewline; Write-Host '[N] No' -ForegroundColor Red"
choice /c YN /n >nul
if errorlevel 2 goto finish
start "" "%OUT%"

:finish
exit /b 0
