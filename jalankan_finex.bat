@echo off
cd /d "%~dp0"
where python >nul 2>&1 || (echo Python belum terpasang. Pasang dari python.org, centang Add to PATH. & pause & exit /b)
python -c "import MetaTrader5" >nul 2>&1 || python -m pip install MetaTrader5
echo Pastikan MT5 Finex sudah terbuka dan login. Jangan tutup jendela ini.
start "" cmd /c "timeout /t 3 >nul & start http://localhost:8791"
python finex_server.py
pause
