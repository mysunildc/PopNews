# 註冊 Windows 工作排程器的三個排程（以目前使用者、登入時執行），都跑 pipeline/run_daily.py：
#   PopNews 每日影片   每天 07:00      早報
#   PopNews 晚報       每天 19:00      --edition pm
#   PopNews 一週回顧   每週日 21:00    --edition week（使用者 2026-12-20：和 19:00 的晚報隔 2 小時）
# 用法：pwsh -File pipeline/register_task.ps1 [-At 07:00] [-PmAt 19:00] [-WeekAt 21:00]
# 錯過時間（關機、睡眠）會在下次開機登入後補跑；同一集已上傳過不會重傳。
param([string]$At = "07:00", [string]$PmAt = "19:00", [string]$WeekAt = "21:00")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path (Split-Path -Parent (Get-Command python).Source) "pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "找不到 pythonw.exe：$pythonw" }
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$tasks = @(
    @{ Name = "PopNews 每日影片"; Args = "pipeline\run_daily.py"; Trigger = (New-ScheduledTaskTrigger -Daily -At $At);
       Note = "PopNews 早報：抓新聞→改寫→配音→render→上傳 YouTube（台灣新聞一分鐘）" },
    @{ Name = "PopNews 晚報"; Args = "pipeline\run_daily.py --edition pm"; Trigger = (New-ScheduledTaskTrigger -Daily -At $PmAt);
       Note = "PopNews 晚報：只看當天 07:00 之後的新聞，避開早報講過的主題" },
    @{ Name = "PopNews 一週回顧"; Args = "pipeline\run_daily.py --edition week";
       Trigger = (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At $WeekAt);
       Note = "PopNews 一週回顧：從本週各集挑 7 則，有後續發展就更新" }
)
foreach ($t in $tasks) {
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument $t.Args -WorkingDirectory $root
    Register-ScheduledTask -TaskName $t.Name -Action $action -Trigger $t.Trigger -Settings $settings `
        -Principal $principal -Description $t.Note -Force | Out-Null
}
$tasks | ForEach-Object { Get-ScheduledTask -TaskName $_.Name | Get-ScheduledTaskInfo } | Select-Object TaskName, NextRunTime
