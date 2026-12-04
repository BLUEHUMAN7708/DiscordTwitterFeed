# 初回セットアップ: 仮想環境を作り、依存パッケージを入れる
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host ".env を作成しました。DISCORD_TOKEN を記入してください。" }
