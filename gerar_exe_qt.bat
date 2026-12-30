@echo off
cd /d "%~dp0"
python -m PyInstaller app_qt.py --onefile --windowed --name "ImpressaoINV_Qt" --noconfirm --clean ^
  --workpath build_qt --specpath build_qt --distpath dist ^
  --paths "%~dp0" --exclude-module streamlit --exclude-module tkinter
echo.
echo Pronto: dist\ImpressaoINV_Qt.exe
pause
