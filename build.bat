@echo off
rem Gera dist\LogFilter.exe. Precisa de Python 3.10+ instalado (marque "Add python to PATH").
rem O .exe resultante NAO precisa de Python na maquina onde for usado.
setlocal
cd /d "%~dp0"
python -m venv .venv-build || goto erro
call .venv-build\Scripts\activate.bat
python -m pip install --upgrade pip || goto erro
pip install -r requirements-build.txt || goto erro
pyinstaller --noconfirm --clean LogFilter.spec || goto erro
echo.
echo Pronto: %~dp0dist\LogFilter.exe
pause
exit /b 0
:erro
echo.
echo Falhou. Veja a mensagem acima.
pause
exit /b 1
