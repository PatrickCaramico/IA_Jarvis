@echo off
title J.A.R.V.I.S. - Encerrar Servicos
color 0C

echo.
echo  ==============================================
echo    J.A.R.V.I.S. - Encerrando servicos
echo  ==============================================
echo.

echo  Parando o guardiao (para ele nao religar o JARVIS)...
powershell -NoProfile -Command "$f=Join-Path '%~dp0' 'logs\guardiao.pid'; if (Test-Path $f) { $i=Get-Content $f -ErrorAction SilentlyContinue; if ($i) { Stop-Process -Id $i -Force -ErrorAction SilentlyContinue }; Remove-Item $f -ErrorAction SilentlyContinue }"

echo  Parando backend (porta 8000)...
rem V9.6.8: so encerra o que for reconhecido como JARVIS; outro programa na porta 8000 fica como esta (vai para o ligar.log)
if exist "%~dp0backend\venv\Scripts\python.exe" "%~dp0backend\venv\Scripts\python.exe" "%~dp0scripts\ligar_jarvis.py" --liberar-porta

echo  Parando frontend (porta 5173)...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 5173 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"

echo  Parando o ouvido offline...
powershell -NoProfile -Command "$f=Join-Path '%~dp0' 'logs\ouvido.pid'; if (Test-Path $f) { $i=Get-Content $f -ErrorAction SilentlyContinue; if ($i) { Stop-Process -Id $i -Force -ErrorAction SilentlyContinue }; Remove-Item $f -ErrorAction SilentlyContinue }"

rem V9.6.1: solta a trava do Iniciar (logs\iniciar.lock). Um Iniciar interrompido no meio deixava a trava, e o
rem proximo Iniciar manual saia sem ligar nada por ate 15 min.
rmdir "%~dp0logs\iniciar.lock" 2>nul

echo.
echo  [OK] Servicos do JARVIS encerrados.
echo.
timeout /t 3 /nobreak >nul
exit
