param(
    [switch]$SkipDeps
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $venvPython)) {
    $systemPython = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $systemPython) {
        throw "未找到 Python。请安装 Python 3.10+ 并勾选 Add Python to PATH。"
    }
    Write-Host "创建虚拟环境 .venv ..."
    & $systemPython -m venv (Join-Path $PSScriptRoot ".venv")
    if ($LASTEXITCODE -ne 0) { throw "创建虚拟环境失败。" }
}

if (-not $SkipDeps) {
    Write-Host "安装依赖 ..."
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "升级 pip 失败。" }
    & $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements-dev.txt")
    if ($LASTEXITCODE -ne 0) { throw "安装依赖失败。" }
}

Write-Host "重新生成内置音效和图标 ..."
& $venvPython (Join-Path $PSScriptRoot "tools\generate_assets.py")
if ($LASTEXITCODE -ne 0) { throw "生成资源失败。" }

Write-Host "使用 PyInstaller 打包单文件 exe ..."
& $venvPython -m PyInstaller --noconfirm --clean (Join-Path $PSScriptRoot "KeyTone.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败。" }

$exe = Join-Path $PSScriptRoot "dist\KeyTone.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "没有找到打包产物：$exe" }

$sizeMb = [math]::Round((Get-Item -LiteralPath $exe).Length / 1MB, 1)
Write-Host ""
Write-Host "打包完成：$exe ($sizeMb MB)"
Write-Host "双击该 exe 即可运行；它不依赖本机的 Python 环境。"
