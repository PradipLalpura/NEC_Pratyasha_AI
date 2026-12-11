@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Pratyasha AI - E-Cell SIT & NEC Strategy Workbench
cd /d "%~dp0"

set "WB_ROOT=%~dp0"
if "%WB_ROOT:~-1%"=="\" set "WB_ROOT=%WB_ROOT:~0,-1%"
set "CACHE_ROOT=%WB_ROOT%\.cache"

echo ========================================================================
echo   PRATYASHA AI  ^|  E-Cell SIT ^& NEC Local Strategy Workbench
echo   Root: %WB_ROOT%
echo ========================================================================

REM --- 1. Clean up any orphaned llama-server holding ghost VRAM ---
taskkill /F /IM llama-server.exe >nul 2>&1

REM --- 2. Strict Partition Isolation (Protects C:\ from model/wheel bloat) ---
for %%D in (
    "%CACHE_ROOT%\uv"
    "%CACHE_ROOT%\python"
    "%CACHE_ROOT%\hf"
    "%CACHE_ROOT%\fastembed"
    "%CACHE_ROOT%\ollama"
    "%CACHE_ROOT%\npm"
    "%CACHE_ROOT%\pip"
    "%CACHE_ROOT%\mpl"
    "%CACHE_ROOT%\tmp"
    "%WB_ROOT%\bin"
    "%WB_ROOT%\models"
    "%WB_ROOT%\exports"
    "%WB_ROOT%\data\ecell"
    "%WB_ROOT%\data\cases"
    "%WB_ROOT%\data\ocr_cache"
    "%WB_ROOT%\data\lancedb"
) do (
    if not exist "%%~D" mkdir "%%~D"
)

set "UV_CACHE_DIR=%CACHE_ROOT%\uv"
set "UV_PYTHON_INSTALL_DIR=%CACHE_ROOT%\python"
set "HF_HOME=%CACHE_ROOT%\hf"
set "FASTEMBED_CACHE_PATH=%CACHE_ROOT%\fastembed"
set "OLLAMA_MODELS=%CACHE_ROOT%\ollama"
set "NPM_CONFIG_CACHE=%CACHE_ROOT%\npm"
set "PIP_CACHE_DIR=%CACHE_ROOT%\pip"
set "MPLCONFIGDIR=%CACHE_ROOT%\mpl"
set "TEMP=%CACHE_ROOT%\tmp"
set "TMP=%CACHE_ROOT%\tmp"
set "PRATYASHA_ROOT=%WB_ROOT%"
set "PATH=%WB_ROOT%\bin;%PATH%"

REM --- 3. Probe Free GPU VRAM via nvidia-smi (MiB) ---
set "FREE_VRAM=0"
for /f "usebackq tokens=*" %%A in (`nvidia-smi "--query-gpu=memory.free" "--format=csv,noheader,nounits" 2^>nul`) do (
    set "FREE_VRAM=%%A"
    goto :vram_done
)
:vram_done
for /f "tokens=1 delims=. " %%V in ("%FREE_VRAM%") do set "FREE_VRAM=%%V"
echo(%FREE_VRAM%| findstr /R "^[0-9][0-9]*$" >nul || set "FREE_VRAM=0"

set "TIER=C"
set "MODEL_FILE=%WB_ROOT%\models\Qwen3.5-2B-Q8_0.gguf"
set "MMPROJ_FILE=%WB_ROOT%\models\mmproj-Qwen3.5-2B-F16.gguf"
set "CTX_SIZE=8192"

if %FREE_VRAM% GEQ 4900 (
    set "TIER=A"
    set "MODEL_FILE=%WB_ROOT%\models\Qwen3.5-4B-Q4_K_M.gguf"
    set "MMPROJ_FILE=%WB_ROOT%\models\mmproj-Qwen3.5-4B-F16.gguf"
    set "CTX_SIZE=16384"
) else if %FREE_VRAM% GEQ 3300 (
    set "TIER=B"
    set "MODEL_FILE=%WB_ROOT%\models\Qwen3.5-4B-IQ4_XS.gguf"
    set "MMPROJ_FILE=%WB_ROOT%\models\mmproj-Qwen3.5-4B-F16.gguf"
    set "CTX_SIZE=8192"
)

if not exist "%MODEL_FILE%" (
    if exist "%WB_ROOT%\models\Qwen3.5-4B-IQ4_XS.gguf" (
        set "TIER=B"
        set "MODEL_FILE=%WB_ROOT%\models\Qwen3.5-4B-IQ4_XS.gguf"
        set "MMPROJ_FILE=%WB_ROOT%\models\mmproj-Qwen3.5-4B-F16.gguf"
        set "CTX_SIZE=8192"
    ) else if exist "%WB_ROOT%\models\Qwen3.5-2B-Q8_0.gguf" (
        set "TIER=C"
        set "MODEL_FILE=%WB_ROOT%\models\Qwen3.5-2B-Q8_0.gguf"
        set "MMPROJ_FILE=%WB_ROOT%\models\mmproj-Qwen3.5-2B-F16.gguf"
        set "CTX_SIZE=8192"
    )
)

echo [Hardware] Free VRAM: %FREE_VRAM% MiB  ^|  Selected Tier: %TIER% (%CTX_SIZE% ctx)
set "PRATYASHA_VRAM_TIER=%TIER%"
set "PRATYASHA_CTX_SIZE=%CTX_SIZE%"

REM --- 4. Optional Setup Trigger (--setup) ---
set "OPEN_BROWSER=1"
set "RUN_SETUP=0"
for %%A in (%*) do (
    if /I "%%~A"=="--setup" set "RUN_SETUP=1"
    if /I "%%~A"=="--no-browser" set "OPEN_BROWSER=0"
)

if "%RUN_SETUP%"=="1" (
    echo [Setup] Running Pratyasha AI model ^& runtime installer...
    powershell -ExecutionPolicy Bypass -File "%WB_ROOT%\scripts\download_assets.ps1" -Tier "%TIER%"
)

REM --- 5. Bootstrap Node DOCX Engine Dependencies ---
where node >nul 2>&1
if errorlevel 1 (
    echo [Warning] Node.js not found in PATH. DOCX builder and anti-slop JS validator require Node >= 18.
) else (
    if not exist "%WB_ROOT%\docx_engine\node_modules\docx\package.json" (
        echo [Setup] Installing docx package inside docx_engine...
        pushd "%WB_ROOT%\docx_engine"
        call npm install --no-audit --no-fund --cache "%CACHE_ROOT%\npm"
        popd
    )
)

REM --- 6. Bootstrap uv + Python 3.12 + .venv inside Workbench ---
where uv >nul 2>&1
if errorlevel 1 (
    if not exist "%WB_ROOT%\bin\uv.exe" (
        echo [Setup] Installing uv locally into %WB_ROOT%\bin ...
        powershell -ExecutionPolicy Bypass -Command "$env:UV_INSTALL_DIR='%WB_ROOT%\bin'; irm https://astral.sh/uv/install.ps1 | iex"
    )
)

if not exist "%WB_ROOT%\.venv\Scripts\python.exe" (
    echo [Setup] Provisioning isolated Python 3.12 environment on D:\...
    uv python install 3.12
    if errorlevel 1 (
        echo [Error] Failed to install Python 3.12 via uv. Check internet connection and retry.
        pause
        exit /b 1
    )
    uv venv "%WB_ROOT%\.venv" --python 3.12
    uv pip install --python "%WB_ROOT%\.venv\Scripts\python.exe" -r "%WB_ROOT%\requirements.txt"
    if errorlevel 1 (
        echo [Error] Python dependency installation failed.
        pause
        exit /b 1
    )
)

REM --- 7. Launch llama-server if binary & GGUF model are present ---
set "LLM_READY=0"
if exist "%WB_ROOT%\bin\llama-server.exe" (
    if exist "%MODEL_FILE%" (
        echo [LLM] Launching llama-server on 127.0.0.1:8081 ...
        if exist "%MMPROJ_FILE%" (
            start "Pratyasha-LLM" /B "%WB_ROOT%\bin\llama-server.exe" -m "%MODEL_FILE%" --mmproj "%MMPROJ_FILE%" -ngl 999 -np 1 -c %CTX_SIZE% -ctk q8_0 -ctv q8_0 --flash-attn on --reasoning-budget 512 --host 127.0.0.1 --port 8081 --alias pratyasha-local > "%CACHE_ROOT%\llama-server.log" 2>&1
        ) else (
            echo [Warning] Multimodal projector missing (%MMPROJ_FILE%^). Starting text-only mode.
            start "Pratyasha-LLM" /B "%WB_ROOT%\bin\llama-server.exe" -m "%MODEL_FILE%" -ngl 999 -np 1 -c %CTX_SIZE% -ctk q8_0 -ctv q8_0 --flash-attn on --reasoning-budget 512 --host 127.0.0.1 --port 8081 --alias pratyasha-local > "%CACHE_ROOT%\llama-server.log" 2>&1
        )

        echo [LLM] Waiting for GPU model load on 127.0.0.1:8081 ...
        set /a WAIT_COUNT=0
        :wait_llm_loop
        set /a WAIT_COUNT+=1
        powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8081/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
        if not errorlevel 1 (
            set "LLM_READY=1"
            goto :llm_up
        )
        if !WAIT_COUNT! GEQ 60 (
            echo [Warning] llama-server did not answer /health within 60s. Check %CACHE_ROOT%\llama-server.log.
            goto :llm_up
        )
        timeout /t 1 /nobreak >nul
        goto :wait_llm_loop
    )
)

:llm_up
if "%LLM_READY%"=="1" (
    echo [LLM] Running 1-token warm-up to clear CUDA JIT compilation delay...
    powershell -NoProfile -Command "try { Invoke-RestMethod -Uri 'http://127.0.0.1:8081/v1/chat/completions' -Method Post -ContentType 'application/json' -Body '{\"messages\":[{\"role\":\"user\",\"content\":\"ok\"}],\"max_tokens\":1}' -TimeoutSec 20 | Out-Null } catch {}"
    echo [LLM] Ready at http://127.0.0.1:8081
) else (
    echo [Notice] llama-server binary or GGUF model not yet installed.
    echo          Run:  powershell -ExecutionPolicy Bypass -File scripts\download_assets.ps1
    echo          Launching Pratyasha AI UI anyway in Setup + Offline RAG Mode...
)

REM --- 8. Launch FastAPI + Pratyasha AI UI ---
echo [Server] Starting Pratyasha AI at http://127.0.0.1:8000 ...
if "%OPEN_BROWSER%"=="1" (
    start "" "http://127.0.0.1:8000"
)
"%WB_ROOT%\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000

echo [Cleanup] Stopping llama-server...
taskkill /F /IM llama-server.exe >nul 2>&1
endlocal
