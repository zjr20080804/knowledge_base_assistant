<#
.SYNOPSIS
    文件备份：把 ./data（含 knowledge 原始文档、上传文件）打成 tar.gz。

.DESCRIPTION
    为什么用 alpine 容器打包而不是 Compress-Archive：
      - Windows 自带的 zip 会丢 Unix 权限、符号链接
      - tar.gz 在 Linux 服务器上能直接 tar -xzf 恢复
      - 只读挂载源目录，避免误改

.PARAMETER OutDir
    产物目录，由 backup.ps1 传入（.../files）。
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$srcDir      = Join-Path $projectRoot 'data'
$outDir      = (Resolve-Path $OutDir).Path
$outFile     = Join-Path $outDir 'data.tar.gz'

if (-not (Test-Path $srcDir)) {
    Write-Error "找不到要备份的目录: $srcDir"
    exit 1
}

Write-Host "    打包 $srcDir"
docker run --rm -v "${srcDir}:/src:ro" -v "${outDir}:/backup" alpine `
    sh -c "tar czf /backup/data.tar.gz -C /src ."

if ($LASTEXITCODE -ne 0) {
    Write-Error "tar 打包失败"
    exit 1
}

if (-not (Test-Path $outFile)) {
    Write-Error "产物不存在: $outFile"
    exit 1
}

$size = (Get-Item $outFile).Length
if ($size -lt 100) {
    Write-Error "产物过小（$size 字节），疑似空目录"
    exit 1
}

Write-Host "    完成: data.tar.gz ($size 字节)"
exit 0
