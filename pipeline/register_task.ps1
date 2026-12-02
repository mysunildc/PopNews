# 註冊 Windows 工作排程器：每天 07:00 跑 pipeline/run_daily.py（以目前使用者、登入時執行）
# 用法：pwsh -File pipeline/register_task.ps1 [-At 07:00]
# 錯過時間（關機、睡眠）會在下次開機登入後補跑；同一天已上傳過不會重傳。
param([string]$At = "07:00")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path (Split-Path -Parent (Get-Command python).Source) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "找不到 pythonw.exe：$pythonw" }
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "pipeline\run_daily.py" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "PopNews 每日影片" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "PopNews：抓新聞→改寫→配音→render→上傳 YouTube（台灣新聞一分鐘）" -Force | Out-Null
Get-ScheduledTask -TaskName "PopNews 每日影片" | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
