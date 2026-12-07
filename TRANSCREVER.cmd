@echo off
setlocal
title braw-transcribe

REM ===================================================================
REM  Arraste um arquivo .braw (ou uma pasta) para cima deste arquivo,
REM  ou de dois cliques e digite o caminho.
REM
REM  As saidas vao para a pasta  saida\  aqui do lado.
REM ===================================================================

REM Guarda a pasta do script ANTES de qualquer shift: o shift desloca o %0
REM tambem, e ai o %~dp0 passa a apontar para o argumento, nao para o script.
set "RAIZ=%~dp0"

if not "%~1"=="" goto ARRASTOU

echo.
echo   =================================================
echo     braw-transcribe  -  transcricao pt-BR de .braw
echo   =================================================
echo.
echo   Dica: da proxima vez, arraste o arquivo .braw
echo   direto para cima deste atalho.
echo.
set /p "ALVO=  Caminho do arquivo ou pasta: "
if "%ALVO%"=="" goto FIM
call :PROCESSAR "%ALVO%"
goto FIM

:ARRASTOU
call :PROCESSAR "%~1"
shift
if not "%~1"=="" goto ARRASTOU
goto FIM

:PROCESSAR
echo.
echo   Processando: %~1
echo.
uv run --directory "%RAIZ%programa" braw-transcribe run "%~1" -o "%RAIZ%saida"
exit /b

:FIM
echo.
echo   ---------------------------------------------------
echo    Legendas .....: %RAIZ%saida\legendas
echo    Transcricoes .: %RAIZ%saida\transcricoes
echo   ---------------------------------------------------
echo.
pause
