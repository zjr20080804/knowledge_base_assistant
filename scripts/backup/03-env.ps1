<#
.SYNOPSIS
    配置备份：复制 .env（密钥、连接串）。

.DESCRIPTION
    .env 不进 Git、不进镜像，但它是“丢了就得全部重配”的东西，所以单独备份。
    注意：产物是明文。放到异地/交给别人之前必须加密（gpg 或 7z -p）。
    服务器上建议同时限制权限：chmod 600。

.PARAMETER OutDir
    产物目录，由 backup.ps1 传入（.../env）。
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$source      = Join-Path $projectRoot '.env'
$outDir      = (Resolve-Path $OutDir).Path
$target      = Join-Path $outDir 'env.txt'

if (-not (Test-Path $source)) {
    Write-Error "找不到 .env: $source"
    exit 1
}

Copy-Item -Path $source -Destination $target -Force

if ((Get-Item $target).Length -lt 10) {
    Write-Error ".env 内容异常（过小）"
    exit 1
}

Write-Warning "env.txt 是明文密钥，异地存放前请加密"

Write-Host "    完成: env.txt"
exit 0
