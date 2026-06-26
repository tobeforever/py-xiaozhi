param()

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..\..')
$appExeBaseName = -join ([char[]](0x5C0F, 0x667A, 0x41, 0x49, 0x8BED, 0x97F3, 0x52A9, 0x624B))
$appExeName = '{0}.exe' -f $appExeBaseName
$pythonExe = Join-Path $projectRoot '.venv\Scripts\python.exe'
$distDir = Join-Path $projectRoot ('dist\{0}' -f $appExeBaseName)
$buildWorkDir = Join-Path $projectRoot 'build\pyinstaller'
$specDir = Join-Path $projectRoot '.unifypy'

function Add-CurrentWindowsPath {
    $machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machinePath;$userPath;$env:Path"
}

function Assert-CommandAvailable {
    param(
        [Parameter(Mandatory = $true)]
        [string]$CommandName,
        [Parameter(Mandatory = $true)]
        [string]$InstallHint
    )

    if (-not (Get-Command $CommandName -ErrorAction SilentlyContinue)) {
        throw "$CommandName was not found. $InstallHint"
    }
}

function Assert-PythonEnvironment {
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        throw "Python executable not found: $pythonExe. Run: uv sync --extra gui --group dev"
    }

    & $pythonExe -X utf8 -c "import PyInstaller" 2>$null
    if ($LASTEXITCODE -eq 0) {
        return
    }

    Assert-CommandAvailable 'uv.exe' 'Install uv, or install PyInstaller manually.'
    Write-Host '[INFO] Installing PyInstaller dependency...'
    & uv pip install --python $pythonExe pyinstaller
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to install PyInstaller dependency.'
    }
}

function Invoke-PyInstallerBuild {
    if (Test-Path -LiteralPath $distDir) {
        Remove-Item -LiteralPath $distDir -Recurse -Force
    }

    if (-not (Test-Path -LiteralPath $specDir)) {
        New-Item -ItemType Directory -Path $specDir | Out-Null
    }

    $args = @(
        '-m', 'PyInstaller',
        (Join-Path $projectRoot 'main.py'),
        '--name', $appExeBaseName,
        '--onedir',
        '--windowed',
        '--clean',
        '--noconfirm',
        '--contents-directory', '.',
        '--distpath', (Join-Path $projectRoot 'dist'),
        '--workpath', $buildWorkDir,
        '--specpath', $specDir,
        '--icon', (Join-Path $projectRoot 'assets\icon.png'),
        '--add-data', ('{0};models' -f (Join-Path $projectRoot 'models')),
        '--add-data', ('{0};src' -f (Join-Path $projectRoot 'src')),
        '--add-data', ('{0};libs\libopus\win\x64' -f (Join-Path $projectRoot 'libs\libopus\win\x64\opus.dll')),
        '--add-data', ('{0};libs\webrtc_apm\windows\x64' -f (Join-Path $projectRoot 'libs\webrtc_apm\windows\x64\libwebrtc_apm.dll')),
        '--add-data', ('{0};assets' -f (Join-Path $projectRoot 'assets'))
    )

    Write-Host '[INFO] Running PyInstaller...'
    & $pythonExe -X utf8 @args
    if ($LASTEXITCODE -ne 0) {
        throw 'PyInstaller build failed.'
    }
}

function Assert-DistOutput {
    $mainExe = Join-Path $distDir $appExeName
    if (-not (Test-Path -LiteralPath $mainExe)) {
        throw "PyInstaller output executable not found: $mainExe"
    }
}

Add-CurrentWindowsPath
Assert-PythonEnvironment
Invoke-PyInstallerBuild
Assert-DistOutput

Write-Host '[OK] Build completed. Dist output directory:'
Write-Host $distDir