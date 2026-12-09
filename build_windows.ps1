[CmdletBinding()]
param(
    [switch]$SkipInstall,
    # Local CUDA build in .venv-gpu, packed on its own Velopack channel so the
    # GitHub (CPU) feed never replaces it. See docs/getting-started.md.
    [switch]$Gpu
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "The murmur release build must run on Windows."
}

$gpuChannel = "win-gpu"

$repoRoot = $PSScriptRoot
$venvName = if ($Gpu) { ".venv-gpu" } else { ".venv" }
$venvPath = Join-Path $repoRoot $venvName
$pythonPath = Join-Path $venvPath "Scripts\python.exe"
$generatedPath = Join-Path $repoRoot "build\windows"
$executablePath = Join-Path $repoRoot "dist\murmur\murmur.exe"
$gpuReleasesPath = Join-Path $repoRoot "releases-gpu"

Push-Location $repoRoot
try {
    if (-not $SkipInstall) {
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            throw "uv is required to install build dependencies: https://docs.astral.sh/uv/"
        }
        # Torch comes from the cpu or cu126 group in pyproject.toml. --inexact
        # keeps the dev extra in a shared .venv.
        $torchGroup = if ($Gpu) { @("--no-default-groups", "--group", "cu126") } else { @() }
        $previousEnvironment = $env:UV_PROJECT_ENVIRONMENT
        $env:UV_PROJECT_ENVIRONMENT = $venvPath
        try {
            uv sync --locked --inexact --extra packaging @torchGroup
        }
        finally {
            $env:UV_PROJECT_ENVIRONMENT = $previousEnvironment
        }
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install murmur packaging dependencies into $venvName."
        }
    }

    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
        throw "$venvName does not exist. Run without -SkipInstall to create it."
    }

    if ($Gpu -and -not (Get-Command vpk -ErrorAction SilentlyContinue)) {
        $vpkVersion = & $pythonPath -c "import re, tomllib; deps = tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies']; print(next(re.fullmatch(r'velopack==(\S+)', d)[1] for d in deps if d.startswith('velopack==')))"
        throw "vpk is required for -Gpu. Install the version matching the velopack pin: dotnet tool install -g vpk --version $vpkVersion"
    }

    if ($Gpu) {
        $cudaVersion = & $pythonPath -c "import torch; print(torch.version.cuda or '')"
        if ($LASTEXITCODE -ne 0 -or -not $cudaVersion) {
            throw "$venvName has CPU-only Torch. Run without -SkipInstall to install the cu126 group."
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
