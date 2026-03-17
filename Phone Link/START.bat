@echo off
title T101 v5.0 - System Launcher
color 0B
echo.
echo  ████████╗ ██╗ ██████╗  ██╗
echo      ██╔╝███║██╔═████╗███║
echo     ██╔╝ ╚██║██║██╔██║╚██║
echo    ██╔╝   ██║████╔╝██║ ██║
echo   ██████╗ ██║╚██████╔╝ ██║
echo   ╚═════╝ ╚═╝ ╚═════╝  ╚═╝
echo        v5.0 - WEB + BOT
echo  ===================================
echo.
echo [1/4] Kutubxonalar o'rnatilmoqda...
pip install -r requirements.txt -q
echo.
echo [2/4] Admin konfiguratsiya joylashtirilmoqda...
if not exist "%USERPROFILE%\T101_Data" mkdir "%USERPROFILE%\T101_Data"
if not exist "%USERPROFILE%\T101_Data\admin.json" (
    copy /Y admin.json "%USERPROFILE%\T101_Data\admin.json" > nul
    echo    admin.json joylashtirildi!
) else (
    echo    admin.json allaqachon mavjud, o'zgartirilmadi.
)
echo.
echo [3/4] Web server ishga tushmoqda (localhost:8765)...
start "" /B python server.py
timeout /t 2 /nobreak > nul
echo.
echo [4/4] Telegram bot ishga tushmoqda...
start "" /B python bot.py
echo.
echo ===================================
echo  ✅ T101 v5.0 TAYYOR!
echo.
echo  Web Dashboard: http://localhost:8765
echo  Telegram: /start yuboring
echo.
echo  Yopish uchun shu oynani yoping.
echo ===================================
start http://localhost:8765
pause
