# Register a daily Windows Task Scheduler job that runs the pipeline through Claude Code (headless).
# Usage (PowerShell, from the repo folder):  .\schedule_daily.ps1 [-Time 08:10]
# Needs: Claude Code installed and logged in (`claude` on PATH), DAILY_TASK.md filled in, and the Google Sheets connector
# available to Claude Code. UNTESTED: run it once by hand first (see below) and check the sheet before trusting the schedule.
param([string]$Time = "08:10")

$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$log  = Join-Path $repo "last_run.log"
$cmd  = "Set-Location '$repo'; claude -p 'Follow the instructions in DAILY_TASK.md exactly and report the result.' *> '$log'"
$action  = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Hidden -Command `"$cmd`""
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "DailyJobCheck" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Output "Scheduled DailyJobCheck daily at $Time. Output goes to $log"
Write-Output "Test it now with: Start-ScheduledTask -TaskName DailyJobCheck"
Write-Output "Remove it with:   Unregister-ScheduledTask -TaskName DailyJobCheck -Confirm:`$false"
