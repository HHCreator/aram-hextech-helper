@echo off
rem Creates "desktop" and "Start menu" shortcuts for AramHexHelper.exe. Shipped next to the exe as a Chinese-named .bat file.
rem Keep this file ASCII-only: cmd reads .bat files in the system code page.
rem The real work (and all Chinese messages) is done by the exe itself: AramHexHelper.exe --create-shortcuts
setlocal
set "EXE=%~dp0AramHexHelper.exe"
if not exist "%EXE%" (
    echo Cannot find "%EXE%".
    echo Keep this file in the same folder as AramHexHelper.exe and the _internal folder.
    pause
    exit /b 1
)
rem "start" so this black window closes right away; the exe shows its own message box.
start "" "%EXE%" --create-shortcuts %*
exit /b 0
