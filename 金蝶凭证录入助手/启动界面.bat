
@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Kingdee Voucher Assistant

where python >nul 2>nul
if not errorlevel 1 (
    python gui.py
    goto :done
)

where py >nul 2>nul
if not errorlevel 1 (
    py gui.py
    goto :done
)

echo.
echo [ERROR] Python not found.
echo Please install Python 3 first, and tick "Add Python to PATH".
echo.

:done
pause
