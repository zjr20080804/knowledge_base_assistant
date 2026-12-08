<#
.SYNOPSIS
    读取容器日志并只保留 JSON 行（过滤掉 MCP 子进程等非 JSON 输出）。

.DESCRIPTION
    背景：MCP 文件服务器是独立子进程，用第三方的 rich handler 输出多行纯文本，
    会混进 docker logs，导致 ConvertFrom-Json 解析失败。

    这个脚本是“采集端过滤”的最小实现：只保留以 { 开头的行，其余丢弃。
    以后接 Loki/ELK，用它们各自的过滤规则做同样的事。

.PARAMETER Service
    compose 服务名，默认 app。

.PARAMETER Tail
    读取最后多少行，默认 200。

.PARAMETER Since
    只读最近多久（如 10m、1h），与 docker logs --since 一致。

.EXAMPLE
    .\scripts\logs.ps1 -Tail 50

.EXAMPLE
    .\scripts\logs.ps1 -Tail 500 | Where-Object { $_.event -eq 'chat.request' }
#>
[CmdletBinding()]
param(
    [string]$Service = 'app',
    [int]$Tail = 200,
    [string]$Since = ''
)

$ErrorActionPreference = 'Stop'

# docker logs 输出的是 UTF-8 字节，而 Windows 控制台默认代码页常是 GBK(936)
# 不显式指定的话，中文会显示成“涓氬姟寮傚父”这种乱码
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

$dockerArgs = @('compose', 'logs', $Service, '--no-log-prefix')
if ($Since) { $dockerArgs += @('--since', $Since) } else { $dockerArgs += @('--tail', "$Tail") }

Push-Location $repoRoot
try {
    $raw = & docker @dockerArgs 2>$null
} finally {
    Pop-Location
}

# 只留 JSON 行：MCP 的日志形如 "[12/07/26 18:10:26] INFO ..."，会被这里丢掉
$jsonLines = $raw | Where-Object { $_ -match '^\s*\{' }

$failed = 0
foreach ($line in $jsonLines) {
    try {
        $line | ConvertFrom-Json
    } catch {
        $failed++
        Write-Warning "跳过无法解析的行: $($line.Substring(0, [Math]::Min(80, $line.Length)))"
    }
}

if ($failed -gt 0) {
    Write-Warning "共 $failed 行解析失败（已跳过）"
}
