[CmdletBinding()]
param(
    [string]$EngineRoot = $env:RIDGE_UE_ROOT,
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path,
    [string]$Map = "/Game/Maps/Saburtalo_Blockout/SB_Blockout_01"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($EngineRoot)) {
    throw "Set -EngineRoot or RIDGE_UE_ROOT to the Unreal Engine 5.8 installation root."
}

$EditorCmd = Join-Path $EngineRoot "Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
$EngineVersionFile = Join-Path $EngineRoot "Engine\Build\Build.version"
$ProjectFile = Join-Path $ProjectRoot "RIDGE.uproject"
$MapFile = Join-Path $ProjectRoot "Content\Maps\Saburtalo_Blockout\SB_Blockout_01.umap"
$HLODLayerFile = Join-Path $ProjectRoot "Content\WorldPartition\HLODLayers\HLOD_Saburtalo_Simplified.uasset"
$LogDirectory = Join-Path $ProjectRoot "Saved\Logs\RIDGE_HLOD"

if (-not (Test-Path -LiteralPath $EditorCmd -PathType Leaf)) {
    throw "UnrealEditor-Cmd.exe was not found: $EditorCmd"
}
if (-not (Test-Path -LiteralPath $EngineVersionFile -PathType Leaf)) {
    throw "Unreal Engine Build.version was not found: $EngineVersionFile"
}
$EngineVersion = Get-Content -LiteralPath $EngineVersionFile -Raw | ConvertFrom-Json
if ($EngineVersion.MajorVersion -ne 5 -or $EngineVersion.MinorVersion -ne 8) {
    throw "This HLOD runner requires Unreal Engine 5.8; detected $($EngineVersion.MajorVersion).$($EngineVersion.MinorVersion)."
}
if (-not (Test-Path -LiteralPath $ProjectFile -PathType Leaf)) {
    throw "RIDGE.uproject was not found: $ProjectFile"
}
if (-not (Test-Path -LiteralPath $MapFile -PathType Leaf)) {
    throw "Saburtalo World Partition map must be saved before HLOD building: $MapFile"
}
if (-not (Test-Path -LiteralPath $HLODLayerFile -PathType Leaf)) {
    throw "HLOD Layer asset is missing. First run the Saburtalo importer in UE 5.8: $HLODLayerFile"
}

New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null

function Invoke-RidgeHLODCommand {
    param(
        [Parameter(Mandatory = $true)][string]$Stage,
        [Parameter(Mandatory = $true)][string]$Operation
    )

    $LogFile = Join-Path $LogDirectory ("RIDGE_HLOD_" + $Stage + ".log")
    $Arguments = @(
        $ProjectFile,
        $Map,
        "-run=WorldPartitionBuilderCommandlet",
        "-Builder=WorldPartitionHLODsBuilder",
        "-AllowCommandletRendering",
        "-unattended",
        "-nop4",
        $Operation,
        "-log=$LogFile"
    )

    Write-Host "RIDGE HLOD stage: $Stage"
    & $EditorCmd @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "RIDGE HLOD $Stage failed with exit code $LASTEXITCODE. Inspect $LogFile"
    }
    Write-Host "RIDGE HLOD stage completed: $Stage"
}

Invoke-RidgeHLODCommand -Stage "Setup" -Operation "-SetupHLODs"
Invoke-RidgeHLODCommand -Stage "Build" -Operation "-BuildHLODs"

Write-Host "RIDGE Saburtalo HLOD setup and proxy build commandlets completed."
Write-Host "Review generated proxies in the UE 5.8 Editor and PIE before accepting the result."
