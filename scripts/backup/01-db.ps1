<#
.SYNOPSIS
    数据库备份：pg_dump -Fc（自定义归档，支持并行/选择性恢复）。

.DESCRIPTION
    流程刻意分三步，避免 Windows 编码问题：
      1) 在容器内导出到 /tmp（不受宿主编码影响）
      2) 容器内用 pg_restore -l 校验归档可读（能列出内容 = 没坏）
      3) docker cp 拷到宿主，检查大小

.PARAMETER OutDir
    产物目录，由 backup.ps1 传入（.../db）。
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'

$container = 'pgvector-learn'
$dbName    = 'kb'
$remote    = '/tmp/kb_backup.dump'
$outDir    = (Resolve-Path $OutDir).Path
$localFile = Join-Path $outDir 'kb.dump'

Write-Host "    pg_dump -> $remote"
docker exec $container pg_dump -U postgres -d $dbName -Fc -Z9 -f $remote
if ($LASTEXITCODE -ne 0) {
    Write-Error "pg_dump 失败"
    exit 1
}

Write-Host "    校验归档"
docker exec $container pg_restore -l $remote | Out-Null
if ($LASTEXITCODE -ne 0) {
    docker exec $container rm -f $remote | Out-Null
    Write-Error "归档无法被 pg_restore 读取，判定为损坏"
    exit 1
}

Write-Host "    拷出到宿主"
docker cp "${container}:${remote}" $localFile
if ($LASTEXITCODE -ne 0) {
    Write-Error "docker cp 失败"
    exit 1
}

docker exec $container rm -f $remote | Out-Null

$size = (Get-Item $localFile).Length
if ($size -lt 1024) {
    Write-Error "dump 体积异常（$size 字节），疑似空库"
    exit 1
}

Write-Host "    完成: kb.dump ($size 字节)"
exit 0
