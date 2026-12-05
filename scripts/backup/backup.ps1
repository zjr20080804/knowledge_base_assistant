<#
.SYNOPSIS
    备份总入口：统一时间戳 → 依次执行三个分项脚本 → 写 manifest → 清理过期备份。

.DESCRIPTION
    分项脚本放在同目录下，各管一种“备份方式”：
      01-db.ps1     数据库（pg_dump -Fc）
      02-files.ps1  数据库之外的文件（./data，含 knowledge 原文）
      03-env.ps1    密钥/配置（.env）

    时间戳只在入口生成一次，传给三个脚本，所以一次备份的所有产物共用同一个时间戳目录。

.PARAMETER BackupRoot
    备份根目录。默认 E:\backups\demo，应与项目目录分开，最好在另一块盘。
.PARAMETER KeepDays
    保留天数，默认 7。只删“长得像备份目录”的文件夹（yyyy-MM-dd_HHmm）。

.EXAMPLE
    .\scripts\backup\backup.ps1
    .\scripts\backup\backup.ps1 -BackupRoot D:\backups\demo -KeepDays 14
#>
[CmdletBinding()]
param(
    [string]$BackupRoot = 'E:\backups\demo',
    [int]$KeepDays = 7
)

$ErrorActionPreference = 'Stop'
$scriptDir = $PSScriptRoot

# ---- 统一时间戳：整次备份共用一个目录 ----
# 先写进 .staging- 目录，全部成功后才改名成正式名字（原子操作）。
# 这样“半个备份”永远不会以正式名字出现，避免被误当成有效备份。
$stamp  = Get-Date -Format 'yyyy-MM-dd_HHmm'
$final  = Join-Path $BackupRoot $stamp
$target = Join-Path $BackupRoot ".staging-$stamp"

$dbDir    = Join-Path $target 'db'
$filesDir = Join-Path $target 'files'
$envDir   = Join-Path $target 'env'

New-Item -ItemType Directory -Force -Path $dbDir, $filesDir, $envDir | Out-Null
Write-Host "[backup] 临时目录: $target"

$steps = @(
    @{ Name = 'db';    Script = '01-db.ps1';    Out = $dbDir },
    @{ Name = 'files'; Script = '02-files.ps1'; Out = $filesDir },
    @{ Name = 'env';   Script = '03-env.ps1';   Out = $envDir }
)

$status = @()
foreach ($s in $steps) {
    Write-Host "[backup] --> $($s.Name)"

    # 子脚本可能以两种方式失败：exit N（退出码）或 Write-Error（异常）。
    # 必须都接住，否则异常会中断父脚本，导致“临时目录没被改名”的残留。
    $code = 0
    try {
        & (Join-Path $scriptDir $s.Script) -OutDir $s.Out
        $code = $LASTEXITCODE
    } catch {
        $code = 1
        Write-Host "[backup] $($s.Name) 抛出异常: $($_.Exception.Message)" -ForegroundColor Red
    }

    if ($code -ne 0) {
        $status += "$($s.Name): FAILED (exit $code)"
        $status | Set-Content -Path (Join-Path $target 'manifest.txt') -Encoding utf8
        # 失败不留正式目录，改名成 .failed 保留现场，且不会被当成有效备份
        Rename-Item -Path $target -NewName "$stamp.failed"
        Write-Host "[backup] 失败于 $($s.Name)，现场保留为 $stamp.failed" -ForegroundColor Red
        exit 1
    }
    $status += "$($s.Name): OK"
}

# ---- manifest：说明“这次备的是什么版本、有没有数据、文件是否完整 ----
$manifest = Join-Path $target 'manifest.txt'
$lines = @()
$lines += "backup_time = $stamp"
$lines += "image       = " + (docker inspect kb-app --format '{{.Config.Image}}' 2>$null)
$lines += "alembic     = " + (docker exec pgvector-learn psql -U postgres -d kb -tAc 'select version_num from alembic_version;' 2>$null)
$lines += "chunk_rows  = " + (docker exec pgvector-learn psql -U postgres -d kb -tAc 'select count(*) from kb_chunks_app;' 2>$null)
$lines += ""
$lines += "file`tbytes`tsha256"

foreach ($f in Get-ChildItem $target -Recurse -File | Where-Object { $_.Name -ne 'manifest.txt' }) {
    $rel  = $f.FullName.Substring($target.Length + 1)
    $hash = (Get-FileHash $f.FullName -Algorithm SHA256).Hash
    $lines += "$rel`t$($f.Length)`t$hash"
}

$lines += ""
$lines += $status
$lines | Set-Content -Path $manifest -Encoding utf8

# ---- 全部成功：把临时目录改名成正式名字（原子操作） ----
Rename-Item -Path $target -NewName $stamp
$target = $final

# ---- 清理过期备份 ----
# 只删三类“自己人”的目录，避免 -BackupRoot 写错时误删别的东西：
#   2026-12-05_1714          正常备份
#   2026-12-05_1714.failed   失败的现场
#   .staging-2026-12-05_1714 中断残留（进程被杀时留下的）
$limit = (Get-Date).AddDays(-$KeepDays)
Get-ChildItem $BackupRoot -Directory -ErrorAction SilentlyContinue |
    Where-Object {
        ($_.Name -match '^\d{4}-\d{2}-\d{2}_\d{4}(\.failed)?$' -or
         $_.Name -match '^\.staging-\d{4}-\d{2}-\d{2}_\d{4}$') -and
        $_.CreationTime -lt $limit
    } |
    ForEach-Object {
        Write-Host "[backup] 清理过期备份: $($_.Name)"
        Remove-Item $_.FullName -Recurse -Force
    }

Write-Host "[backup] 完成: $final"
exit 0
