# Register the two KakaoTalk posting tasks in Windows Task Scheduler.
#
# Run once, from the Macro-Pulse repo root, in PowerShell:
#   .\windows\register_kakao_tasks.ps1
#
# Posting times are 09:00 KST (US, Tue-Sat) and 16:00 KST (KR, Mon-Fri).
# If this PC's timezone is IST (as the repo history suggests), pass
# -PcTimeZone IST and the triggers are converted to 05:30 / 12:30 IST.
# Verify the PC timezone first; a wrong trigger posts at the wrong hour.
#
# The tasks only run while the user is logged on, because PC KakaoTalk
# UI automation needs an interactive session. Missed runs are NOT
# caught up later: a stale morning report must not post in the evening.

param(
    [ValidateSet("KST", "IST")]
    [string]$PcTimeZone = "KST",
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

if ($PcTimeZone -eq "IST") {
    $UsTime = "05:30"   # 09:00 KST
    $KrTime = "12:30"   # 16:00 KST
} else {
    $UsTime = "09:00"
    $KrTime = "16:00"
}

function Register-KakaoTask {
    param(
        [string]$Name,
        [string]$Mode,
        [string]$Time,
        [string[]]$Days
    )

    $action = New-ScheduledTaskAction `
        -Execute $Python `
        -Argument "windows\kakao_post.py --mode $Mode" `
        -WorkingDirectory $RepoRoot

    $trigger = New-ScheduledTaskTrigger `
        -Weekly -DaysOfWeek $Days -At $Time

    $settings = New-ScheduledTaskSettingsSet `
        -WakeToRun `
        -StartWhenAvailable:$false `
        -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

    # Interactive logon only: the poster drives the PC KakaoTalk window.
    $principal = New-ScheduledTaskPrincipal `
        -UserId $env:USERNAME -LogonType Interactive

    Register-ScheduledTask `
        -TaskName $Name `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Principal $principal `
        -Description "Macro-Pulse $Mode report to KakaoTalk open chat" `
        -Force | Out-Null

    Write-Host "Registered $Name : $Mode at $Time ($PcTimeZone) on $($Days -join ',')"
}

Register-KakaoTask -Name "MacroPulse-Kakao-US" -Mode "US" -Time $UsTime `
    -Days @("Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
Register-KakaoTask -Name "MacroPulse-Kakao-KR" -Mode "KR" -Time $KrTime `
    -Days @("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")

Write-Host ""
Write-Host "Also add --kakao-package to the existing Macro-Pulse generation"
Write-Host "tasks so outbox packages are produced before these run."
Write-Host "Emergency stop: create outbox\STOP in the repo root."
