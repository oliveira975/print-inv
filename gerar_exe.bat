@echo off
cd /d "%~dp0"
python -m PyInstaller launcher.py --onefile --name "ImpressaoINV" --noconfirm --clean ^
  --workpath build --specpath build --distpath dist ^
  --add-data "%~dp0app.py;." --add-data "%~dp0zebra_core.py;." --add-data "%~dp0preview_zpl.py;." ^
  --collect-all streamlit --copy-metadata streamlit ^
  --hidden-import zebra_core --hidden-import preview_zpl --paths "%~dp0"
echo.
echo Pronto: dist\ImpressaoINV.exe
pause
