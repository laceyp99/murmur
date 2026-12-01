[CmdletBinding()]
param(
    [switch]$SkipInstall,
    # Local CUDA build in venv-gpu, packed on its own Velopack channel so the
    # GitHub (CPU) feed never replaces it. See docs/getting-started.md.
    [switch]$Gpu
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "The murmur release build must run on Windows."
}

# Keep the version in sync with the CPU pin in .github/workflows/release.yml.
# cu126 runs on NVIDIA drivers 560 and newer.
$gpuTorch = "torch==2.13.0+cu126"
$gpuTorchIndex = "https://download.pytorch.org/whl/cu126"
$gpuChannel = "win-gpu"

$repoRoot = $PSScriptRoot
$venvName = if ($Gpu) { "venv-gpu" } else { "venv" }
$pythonPath = Join-Path $repoRoot "$venvName\Scripts\python.exe"
$generatedPath = Join-Path $repoRoot "build\windows"
$executablePath = Join-Path $repoRoot "dist\murmur\murmur.exe"
$gpuReleasesPath = Join-Path $repoRoot "releases-gpu"

if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    throw "Create the build venv before building: py -3.12 -m venv $venvName"
}

Push-Location $repoRoot
try {
    if ($Gpu -and -not (Get-Command vpk -ErrorAction SilentlyContinue)) {
        $vpkVersion = & $pythonPath -c "import re, tomllib; deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; print(next(re.fullmatch(r'velopack==(\S+)', d)[1] for d in deps if d.startswith('velopack==')))"
        throw "vpk is required for -Gpu. Install the version matching the velopack pin: dotnet tool install -g vpk --version $vpkVersion"
    }

    if (-not $SkipInstall) {
        if ($Gpu) {
            # The exact local version, because torch==2.13.0 also matches +cpu.
            & $pythonPath -m pip install $gpuTorch --index-url $gpuTorchIndex
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to install CUDA Torch ($gpuTorch)."
            }
        }
        & $pythonPath -m pip install -e ".[packaging]"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install murmur packaging dependencies."
        }
    }

    if ($Gpu) {
        $cudaVersion = & $pythonPath -c "import torch; print(torch.version.cuda or '')"
        if ($LASTEXITCODE -ne 0 -or -not $cudaVersion) {
            throw "$venvName has CPU-only Torch. Run without -SkipInstall to install $gpuTorch."
        }
        Write-Host "Building with CUDA $cudaVersion Torch"
    }

    & $pythonPath tools\prepare_windows_build.py `
        --repo-root $repoRoot `
        --output-dir $generatedPath
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to prepare Windows build resources."
    }

    & $pythonPath -m PyInstaller --noconfirm --clean packaging\murmur.spec
    if ($LASTEXITCODE -ne 0) {
            throw "PyInstaller failed to build murmur."
    }

    if (-not (Test-Path -LiteralPath $executablePath -PathType Leaf)) {
        throw "Expected executable was not created: $executablePath"
    }

    $versionInfo = (Get-Item -LiteralPath $executablePath).VersionInfo
    $expectedMetadata = @{
        FileDescription = "murmur - Local Speech-to-Text Hotkey App"
        OriginalFilename = "murmur.exe"
        ProductName = "murmur"
    }
    foreach ($field in $expectedMetadata.Keys) {
        if ($versionInfo.$field -ne $expectedMetadata[$field]) {
            throw "Executable metadata check failed for $field."
        }
    }

    $selfCheckLog = Join-Path $generatedPath "self-check-error.txt"
    Remove-Item -LiteralPath $selfCheckLog -ErrorAction SilentlyContinue
    $previousSelfCheckLog = $env:MURMUR_PACKAGING_SELF_CHECK_LOG
    $env:MURMUR_PACKAGING_SELF_CHECK_LOG = $selfCheckLog
    try {
        $selfCheck = Start-Process `
            -FilePath $executablePath `
            -ArgumentList "--packaging-self-check" `
            -WindowStyle Hidden `
            -PassThru
    }
    finally {
        $env:MURMUR_PACKAGING_SELF_CHECK_LOG = $previousSelfCheckLog
    }

    if (-not $selfCheck.WaitForExit(120000)) {
        Stop-Process -Id $selfCheck.Id -ErrorAction SilentlyContinue
        throw "Packaged dependency self-check timed out after 120 seconds."
    }
    if ($selfCheck.ExitCode -ne 0) {
        $failureDetail = if (Test-Path -LiteralPath $selfCheckLog -PathType Leaf) {
            Get-Content -LiteralPath $selfCheckLog -Raw
        }
        else {
            "No Python traceback was captured."
        }
        throw "Packaged dependency self-check failed with exit code $($selfCheck.ExitCode).`n$failureDetail"
    }
    Remove-Item -LiteralPath $selfCheckLog -ErrorAction SilentlyContinue

    Write-Host "Built and validated $executablePath"
    Write-Host "Product version: $($versionInfo.ProductVersion)"

    if ($Gpu) {
        $version = & $pythonPath -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to read the project version."
        }
        # Local installs need no delta history; start clean so an earlier pack
        # of the same version cannot conflict.
        Remove-Item -LiteralPath $gpuReleasesPath -Recurse -Force -ErrorAction SilentlyContinue
        vpk pack --packId murmur --packVersion $version --packTitle murmur `
            --packDir dist\murmur --mainExe murmur.exe --icon build\windows\murmur.ico `
            --channel $gpuChannel --outputDir $gpuReleasesPath
        if ($LASTEXITCODE -ne 0) {
            throw "vpk failed to pack the GPU build."
        }
        Write-Host "GPU installer ($gpuChannel channel) written to $gpuReleasesPath"
    }
}
finally {
    Pop-Location
}
