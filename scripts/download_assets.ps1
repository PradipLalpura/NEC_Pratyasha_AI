param(
    [ValidateSet("Auto", "A", "B", "C", "All")]
    [string]$Tier = "Auto",
    [switch]$Vulkan,
    [switch]$IncludeFallback2B,
    [switch]$IncludeGlmOcr
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$BinDir = Join-Path $Root "bin"
$ModelsDir = Join-Path $Root "models"
$CacheDir = Join-Path $Root ".cache"
$TmpDir = Join-Path $CacheDir "tmp"

New-Item -ItemType Directory -Force -Path $BinDir, $ModelsDir, $TmpDir | Out-Null

# Ensure caches stay off C:\
$env:UV_CACHE_DIR = Join-Path $CacheDir "uv"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $CacheDir "python"
$env:HF_HOME = Join-Path $CacheDir "hf"
$env:FASTEMBED_CACHE_PATH = Join-Path $CacheDir "fastembed"
$env:OLLAMA_MODELS = Join-Path $CacheDir "ollama"

function Get-FreeVramMiB {
    try {
        $raw = nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>$null | Select-Object -First 1
        if ($raw) { return [int]($raw.Trim()) }
    } catch {}
    return 0
}

function Download-FileResumable {
    param([string]$Url, [string]$OutPath)
    if (Test-Path $OutPath) {
        $sizeMB = [math]::Round((Get-Item $OutPath).Length / 1MB, 1)
        Write-Host "[Skip] Already exists ($sizeMB MB): $OutPath" -ForegroundColor Green
        return
    }
    $partPath = "$OutPath.part"
    Write-Host "[Download] $Url -> $OutPath" -ForegroundColor Cyan
    if (Get-Command curl.exe -ErrorAction SilentlyContinue) {
        & curl.exe -L -C - --retry 5 --retry-delay 3 -o "$partPath" "$Url"
        if ($LASTEXITCODE -ne 0) { throw "curl failed downloading $Url" }
    } else {
        Invoke-WebRequest -Uri $Url -OutFile $partPath -UseBasicParsing
    }
    Move-Item -Force -Path $partPath -Destination $OutPath
    $finalMB = [math]::Round((Get-Item $OutPath).Length / 1MB, 1)
    Write-Host "[Done] Saved $finalMB MB: $OutPath" -ForegroundColor Green
}

if ($Tier -eq "Auto") {
    $vram = Get-FreeVramMiB
    if ($vram -ge 4900) { $Tier = "A" }
    elseif ($vram -ge 3300) { $Tier = "B" }
    else { $Tier = "C" }
    Write-Host "[Hardware] Auto-selected Tier $Tier (Free VRAM: $vram MiB)" -ForegroundColor Yellow
}

$drive = Get-PSDrive -Name ($Root.Substring(0, 1))
$freeGB = [math]::Round($drive.Free / 1GB, 2)
Write-Host "[Disk] Free space on $($drive.Name): $freeGB GB" -ForegroundColor Yellow
if ($freeGB -lt 5.0) {
    Write-Warning "Low free disk space ($freeGB GB). Ensure at least 5 GB is available for GGUFs and caches."
}

# 1. Install llama.cpp Windows Binary (CUDA 12.4 + cudart, or Vulkan)
$llamaServer = Join-Path $BinDir "llama-server.exe"
if (-not (Test-Path $llamaServer)) {
    Write-Host "[llama.cpp] Fetching latest Windows build manifest from GitHub..." -ForegroundColor Cyan
    $rels = Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10" -Headers @{ "User-Agent" = "Pratyasha-AI-Installer" }
    $targetRel = $rels | Where-Object { $_.assets | Where-Object { $_.name -like "llama-*-bin-win-*.zip" } } | Select-Object -First 1
    if (-not $targetRel) { throw "Could not locate a Windows binary release on ggml-org/llama.cpp." }

    if ($Vulkan) {
        $mainAsset = $targetRel.assets | Where-Object { $_.name -match "^llama-.*-bin-win-vulkan-x64\.zip$" } | Select-Object -First 1
        $extraAssets = @($mainAsset)
    } else {
        $mainAsset = $targetRel.assets | Where-Object { $_.name -match "^llama-.*-bin-win-cuda-12\.4-x64\.zip$" } | Select-Object -First 1
        $cudartAsset = $targetRel.assets | Where-Object { $_.name -match "^cudart-llama-bin-win-cuda-12\.4-x64\.zip$" } | Select-Object -First 1
        $extraAssets = @($mainAsset, $cudartAsset) | Where-Object { $_ -ne $null }
    }

    foreach ($asset in $extraAssets) {
        $zipPath = Join-Path $TmpDir $asset.name
        Download-FileResumable -Url $asset.browser_download_url -OutPath $zipPath
        Write-Host "[Extract] $($asset.name) -> $BinDir" -ForegroundColor Cyan
        Expand-Archive -Path $zipPath -DestinationPath $BinDir -Force
    }

    # Flatten nested subfolder if archive extracted into bin\<name>\
    if (-not (Test-Path $llamaServer)) {
        $foundExe = Get-ChildItem -Path $BinDir -Recurse -Filter "llama-server.exe" | Select-Object -First 1
        if ($foundExe) {
            Copy-Item -Path (Join-Path $foundExe.DirectoryName "*") -Destination $BinDir -Force
        }
    }
    if (-not (Test-Path $llamaServer)) { throw "llama-server.exe missing after extraction." }
    Write-Host "[OK] llama-server.exe ready in $BinDir" -ForegroundColor Green
} else {
    Write-Host "[Skip] llama-server.exe already installed." -ForegroundColor Green
}

# 2. Download Unsloth Qwen3.5 GGUFs + Vision Projectors
$hf4B = "https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/resolve/main"
$hf2B = "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main"

if ($Tier -eq "A" -or $Tier -eq "All") {
    Download-FileResumable -Url "$hf4B/Qwen3.5-4B-Q4_K_M.gguf" -OutPath (Join-Path $ModelsDir "Qwen3.5-4B-Q4_K_M.gguf")
    Download-FileResumable -Url "$hf4B/mmproj-F16.gguf" -OutPath (Join-Path $ModelsDir "mmproj-Qwen3.5-4B-F16.gguf")
}
if ($Tier -eq "B" -or $Tier -eq "All") {
    Download-FileResumable -Url "$hf4B/Qwen3.5-4B-IQ4_XS.gguf" -OutPath (Join-Path $ModelsDir "Qwen3.5-4B-IQ4_XS.gguf")
    Download-FileResumable -Url "$hf4B/mmproj-F16.gguf" -OutPath (Join-Path $ModelsDir "mmproj-Qwen3.5-4B-F16.gguf")
}
if ($Tier -eq "C" -or $IncludeFallback2B -or $Tier -eq "All") {
    Download-FileResumable -Url "$hf2B/Qwen3.5-2B-Q8_0.gguf" -OutPath (Join-Path $ModelsDir "Qwen3.5-2B-Q8_0.gguf")
    Download-FileResumable -Url "$hf2B/mmproj-F16.gguf" -OutPath (Join-Path $ModelsDir "mmproj-Qwen3.5-2B-F16.gguf")
}

# 3. Optional GLM-OCR via Ollama (for bulk offline Canva PDF scanning)
if ($IncludeGlmOcr) {
    if (Get-Command ollama -ErrorAction SilentlyContinue) {
        Write-Host "[Ollama] Pulling glm-ocr:q8_0 into $env:OLLAMA_MODELS ..." -ForegroundColor Cyan
        & ollama pull glm-ocr:q8_0
    } else {
        Write-Warning "Ollama not found; skipping glm-ocr:q8_0. Live VLM OCR still works via Qwen3.5-4B mmproj."
    }
}

# 4. Pre-warm FastEmbed CPU ONNX models if venv exists
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $venvPy) {
    Write-Host "[RAG] Pre-downloading FastEmbed ONNX models into $env:FASTEMBED_CACHE_PATH ..." -ForegroundColor Cyan
    & $venvPy -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding('nomic-ai/nomic-embed-text-v1.5-Q'); TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2'); print('[OK] FastEmbed models cached.')"
}

Write-Host "`n[Complete] Pratyasha AI assets installed under $Root. Launch with start.bat" -ForegroundColor Green
