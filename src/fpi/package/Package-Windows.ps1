param(
    [string]$Scheme,
    [switch]$All,
    [switch]$PreviewOnly,
    [int]$PreviewLimit = 80
)

$ErrorActionPreference = 'Stop'

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot '..\..\..')
$appExeBaseName = -join ([char[]](0x5C0F, 0x667A, 0x41, 0x49, 0x8BED, 0x97F3, 0x52A9, 0x624B))
$appExeName = '{0}.exe' -f $appExeBaseName
$distDir = Join-Path $projectRoot ('dist\{0}' -f $appExeBaseName)
$projectConfig = Join-Path $PSScriptRoot 'xiaozhi-ai-assistant.packproj.json'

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

function Assert-PackageSource {
    $mainExe = Join-Path $distDir $appExeName
    if (-not (Test-Path -LiteralPath $mainExe)) {
        throw "PyInstaller output executable not found: $mainExe. Run Build-WindowsDist.ps1 first."
    }
}

function Get-PackagingSchemes {
    if (-not (Test-Path -LiteralPath $projectConfig)) {
        throw "InnoPackager project file not found: $projectConfig"
    }

    $project = Get-Content -LiteralPath $projectConfig -Raw -Encoding UTF8 | ConvertFrom-Json
    return @($project.schemes)
}

function Select-PackagingScheme {
    param(
        [Parameter(Mandatory = $true)]
        [array]$Schemes
    )

    Write-Host ''
    Write-Host 'Select package scheme:'
    for ($i = 0; $i -lt $Schemes.Count; $i++) {
        $item = $Schemes[$i]
        Write-Host ('  {0}. {1} ({2}, {3})' -f ($i + 1), $item.schemeName, $item.schemeId, $item.packageType)
    }
    Write-Host '  A. All schemes'
    Write-Host '  Q. Quit'

    while ($true) {
        $choice = Read-PackagingChoice
        if ($choice.Equals('q', [System.StringComparison]::OrdinalIgnoreCase)) {
            Write-Host '[INFO] Packaging cancelled.'
            exit 0
        }
        if ($choice.Equals('a', [System.StringComparison]::OrdinalIgnoreCase)) {
            return @{ All = $true; Scheme = $null }
        }

        $selectedIndex = 0
        if ([int]::TryParse($choice, [ref]$selectedIndex) -and $selectedIndex -ge 1 -and $selectedIndex -le $Schemes.Count) {
            return @{ All = $false; Scheme = $Schemes[$selectedIndex - 1].schemeId }
        }

        Write-Host 'Invalid selection, please try again.'
    }
}

function Read-PackagingChoice {
    if (-not [Console]::IsInputRedirected) {
        Write-Host 'Enter number, A, or Q: ' -NoNewline
        while ($true) {
            $key = [Console]::ReadKey($true)
            $choice = $key.KeyChar.ToString()
            if ([string]::IsNullOrWhiteSpace($choice)) {
                continue
            }

            Write-Host $choice
            return $choice.Trim()
        }
    }

    $rawChoice = Read-Host 'Enter number, A, or Q'
    if ($null -eq $rawChoice) {
        throw 'No package scheme was selected.'
    }

    $choice = $rawChoice.Trim()
    if ([string]::IsNullOrWhiteSpace($choice)) {
        throw 'No package scheme was selected.'
    }

    return $choice
}

$schemes = Get-PackagingSchemes
if (-not $All -and [string]::IsNullOrWhiteSpace($Scheme)) {
    $selection = Select-PackagingScheme -Schemes $schemes
    if ($selection.All) {
        $All = $true
    } else {
        $Scheme = $selection.Scheme
    }
}

if (-not $All) {
    $matchedScheme = @($schemes | Where-Object { $_.schemeId -eq $Scheme })
    if ($matchedScheme.Count -eq 0) {
        throw "Unknown package scheme: $Scheme"
    }
    Write-Host ('[INFO] Selected package scheme: {0} ({1})' -f $matchedScheme[0].schemeName, $matchedScheme[0].schemeId)
} else {
    Write-Host '[INFO] Selected package scheme: all'
}

Add-CurrentWindowsPath
Assert-CommandAvailable 'InnoPackager.Cli.exe' 'Install InnoPackager and ensure it is available in PATH.'
Assert-PackageSource

$schemeArgs = if ($All) { @('--all') } else { @('--scheme', $Scheme) }

if ($PreviewOnly) {
    Write-Host '[INFO] Previewing installer package...'
    InnoPackager.Cli.exe preview --project $projectConfig @schemeArgs --limit $PreviewLimit
    if ($LASTEXITCODE -ne 0) {
        throw 'InnoPackager preview failed.'
    }

    Write-Host '[OK] Preview completed. Installer was not generated.'
    return
}

Write-Host '[INFO] Building installer package...'
InnoPackager.Cli.exe build --project $projectConfig @schemeArgs
if ($LASTEXITCODE -ne 0) {
    throw 'InnoPackager build failed.'
}

Write-Host '[OK] Packaging completed. Installer output directory:'
Write-Host (Join-Path $projectRoot 'installer')
