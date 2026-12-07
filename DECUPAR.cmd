@echo off
setlocal
title braw-transcribe - decupagem

REM ===================================================================
REM  Arraste a PASTA da captacao para cima deste arquivo.
REM
REM  Gera uma pagina HTML com miniaturas, metadados (cena, take, lente),
REM  transcricao e timecode — e abre no navegador ao terminar.
REM
REM  As miniaturas dependem de proxies. Sem eles a pagina sai do mesmo
REM  jeito, so que sem imagem.
REM ===================================================================

set "RAIZ=%~dp0"

if not "%~1"=="" goto ARRASTOU

echo.
echo   =================================================
echo     braw-transcribe  -  folha de decupagem
echo   =================================================
echo.
echo   Dica: da proxima vez, arraste a PASTA da captacao
echo   direto para cima deste atalho.
echo.
set /p "ALVO=  Caminho da pasta: "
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
echo   Indexando: %~1
echo.
uv run --directory "%RAIZ%programa" braw-transcribe indexar "%~1" --abrir -o "%RAIZ%saidadecupagem"
exit /b

:FIM
echo.
echo   ---------------------------------------------------
echo    Folha de decupagem: %RAIZ%saida\decupagem
echo   ---------------------------------------------------
echo.
pause
