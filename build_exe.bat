@echo off
rem MiniKeyMapper : construit l'exe et le paquet de distribution (Windows 10/11, Python 3).
rem Double-cliquer ce fichier, ou le lancer depuis une invite de commandes dans ce dossier.
chcp 65001 >nul
cd /d "%~dp0"

for /f "tokens=2 delims='" %%v in ('findstr /b "APP_VERSION" minikey\about.py') do set VER=%%v
if "%VER%"=="" (echo Version introuvable dans minikey\about.py & goto err)
echo === MiniKeyMapper %VER% ===

echo.
echo [1/3] Dependances...
python -m pip install --upgrade pyinstaller PyQt6 hidapi keyboard || goto err

echo.
echo [2/3] Construction de l'exe...
for /d /r minikey %%d in (__pycache__) do if exist "%%d" rmdir /s /q "%%d"
python -m PyInstaller --noconfirm MiniKeyMapper.spec || goto err

echo.
echo [3/3] Paquet de distribution...
set OUT=release\MiniKeyMapper-%VER%
if exist "%OUT%" rmdir /s /q "%OUT%"
mkdir "%OUT%" || goto err
copy /y dist\MiniKeyMapper.exe "%OUT%\" >nul || goto err
copy /y LICENSE "%OUT%\LICENSE.txt" >nul
copy /y THIRD-PARTY-NOTICES.txt "%OUT%\" >nul
copy /y "release\LISEZMOI - README.txt" "%OUT%\" >nul
rem Source complète exigée par la GPL
powershell -NoProfile -Command "Compress-Archive -Force -Path minikey,tools,MiniKeyMapper.pyw,MiniKeyMapper.spec,build_exe.bat,mkm.ico,LICENSE,THIRD-PARTY-NOTICES.txt,README.md -DestinationPath '%OUT%\MiniKeyMapper-%VER%-source.zip'" || goto err
powershell -NoProfile -Command "Compress-Archive -Force -Path '%OUT%\*' -DestinationPath 'release\MiniKeyMapper-%VER%.zip'" || goto err

echo.
echo Termine :
echo   %CD%\dist\MiniKeyMapper.exe
echo   %CD%\release\MiniKeyMapper-%VER%.zip   (exe + lisez-moi + licence + source)
echo.
pause
exit /b 0

:err
echo.
echo *** ECHEC : voir le message ci-dessus. ***
pause
exit /b 1
