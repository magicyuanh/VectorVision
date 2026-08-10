<#
.SYNOPSIS
    幂等安装 ODA File Converter（winget）。VectorVision 转换桥前置依赖（P0-1，docs/04 §3.2）。

.DESCRIPTION
    行为约定（docs/04 §3.2）：
      1. 检测 ODAFileConverter.exe 是否已安装 → 已安装打印「已安装/跳过」，退出码 0（幂等，DoD F1-1）；
      2. 未安装 → winget install <包ID> --silent --accept-package-agreements；
      3. 安装后重新检测，失败则给出官网兜底指引（风险 R1）。

    注意：PowerShell 工具不回显自身 stdout（已知坑），故本脚本将关键信息写入日志文件
    $LogPath，调用方读取该文件获取结果。

.PARAMETER Force
    强制重新安装（跳过已安装检测）。默认 $false。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\install_oda.ps1
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"

# ---- 常量（可配置） ----
$OdaExePath     = "C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe"
$PackageId      = "ODA.ODAFileConverter"   # docs/04 §3.2：winget 包 ID 以实测为准，如有变更新此处
$LogPath        = Join-Path $PSScriptRoot "install_oda.log"
$WingetCandidates = @(
    "$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe",
    "$env:ProgramFiles\WindowsApps\winget.exe"
)

function Write-Log {
    param([string]$Message)
    $line = "{0} [install_oda] {1}" -f (Get-Date -Format "yyyy-MM-ddTHH:mm:ssZ"), $Message
    Add-Content -Path $LogPath -Value $line -Encoding utf8
}

function Test-OdaInstalled {
    return (Test-Path -LiteralPath $OdaExePath)
}

function Resolve-Winget {
    $cmd = Get-Command winget -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($c in $WingetCandidates) {
        if (Test-Path -LiteralPath $c) { return $c }
    }
    return $null
}

# 清空旧日志（每次运行全新记录）
if (Test-Path -LiteralPath $LogPath) { Remove-Item -LiteralPath $LogPath -Force }
Write-Log "脚本开始。Force=$Force"

# ---- 步骤 1：已安装检测（幂等跳过） ----
if (-not $Force) {
    if (Test-OdaInstalled) {
        Write-Log "ODA 已安装，跳过安装（幂等）。路径: $OdaExePath"
        Write-Output "ODA_ALREADY_INSTALLED"
        exit 0
    }
    Write-Log "ODA 未安装，继续安装流程。"
} else {
    Write-Log "Force 模式：跳过已安装检测，强制执行安装。"
}

# ---- 步骤 2：winget 安装 ----
$winget = Resolve-Winget
if (-not $winget) {
    Write-Log "[ERROR] 未找到 winget。请安装 Windows 应用安装程序后重试，或改用官网手动安装：https://www.opendesign.com/guestfiles/oda_file_converter"
    Write-Output "WINGET_NOT_FOUND"
    exit 2
}
Write-Log "使用 winget: $winget"

$wingetArgs = @(
    "install",
    $PackageId,
    "--silent",
    "--accept-package-agreements",
    "--accept-source-agreements",
    "--disable-interactivity"
)

Write-Log "执行: winget $($wingetArgs -join ' ')"
try {
    & $winget @wingetArgs 2>&1 | ForEach-Object { Write-Log "winget: $_" }
    $installExit = $LASTEXITCODE
} catch {
    Write-Log "[ERROR] winget 调用异常: $($_.Exception.Message)"
    Write-Output "WINGET_INSTALL_FAILED"
    exit 2
}
Write-Log "winget 退出码: $installExit"

if ($installExit -ne 0 -and $installExit -ne 0x8A150019) {
    # 0x8A150019 = 已有更新版本/已安装（winget 常见返回），视同成功
    Write-Log "[ERROR] winget 安装失败（退出码 $installExit）。兜底指引：官网手动下载 https://www.opendesign.com/guestfiles/oda_file_converter"
    Write-Output "WINGET_INSTALL_FAILED"
    exit 2
}

# ---- 步骤 3：安装后复检 ----
if (Test-OdaInstalled) {
    Write-Log "安装成功，ODA 可用。路径: $OdaExePath"
    Write-Output "ODA_INSTALLED"
    exit 0
}

# 安装后未在默认路径找到（可能自定义安装路径）→ 给出指引
Write-Log "[WARN] 安装完成但默认路径未找到 exe（可能自定义安装路径）。请确认后更新 config 的 oda.exe_path。默认路径: $OdaExePath"
Write-Output "ODA_INSTALLED_CUSTOM_PATH"
exit 0
