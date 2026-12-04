# BOTを起動し、落ちたら30秒後に自動で再起動し続ける
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
while ($true) {
    $log = "logs\bot-$(Get-Date -Format yyyyMMdd).log"
    "$(Get-Date -Format s) 起動" | Out-File -Append -Encoding utf8 $log
    & .\.venv\Scripts\python.exe bot.py *>> $log
    "$(Get-Date -Format s) 終了 (exit $LASTEXITCODE)。30秒後に再起動します" | Out-File -Append -Encoding utf8 $log
    Start-Sleep -Seconds 30
}
