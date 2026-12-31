<#
Registers the two Windows Task Scheduler jobs for forward test F1.  NOT RUN AUTOMATICALLY: review it, then run it yourself.

  powershell -ExecutionPolicy Bypass -File forward_f1\schedule\register_tasks.ps1 -Repo D:\ai_forex_bot_f1            (dry run: order_check only)
  powershell -ExecutionPolicy Bypass -File forward_f1\schedule\register_tasks.ps1 -Repo D:\ai_forex_bot -Orders       (live DEMO orders; only after the user approves the final frozen block and `start`)

Times are LOCAL PC time and assume the PC is on Malaysia time (UTC+8, no DST).  London/UK summer time moves the London clock by an hour, so each job has TWO triggers; the job itself decides (from the
PC clock and the frozen rule server = London + 2h) whether it is the right moment, exits quietly (NOT_YET) when it is early, and is idempotent when it runs twice.

  F1_Daily  Mon-Sat 04:55 and 05:55 : server 23:55 -> S1 EXITS only (20th-bar exit at 23:55; dry run also samples all spreads at 23:55).  UK winter: 05:55 is the real run (04:55 = server 22:55 is early
                                      and does nothing); UK summer: 04:55 is the real run (05:55 = server 00:55 finds nothing left to do).
  F1_Entry  Mon-Fri 05:55 and 06:55 : AMENDMENTS 1+2 -- S3 EXITS and S1/S3 ENTRIES at server 01:00:20 (07:00 MYT in UK winter, 06:00 MYT in UK summer).  UK winter: 06:55 (= server 00:55) is the real run and waits to
                                      01:00:20 (05:55 = server 23:55 does nothing); UK summer: 05:55 (= server 00:55) is the real run (06:55 = server 01:55 finds everything ALREADY_DONE).
  F1_S2     Mon-Fri 21:45 and 22:45 : London 14:45 -> month-end job (only acts on the last SPY trading day of a month; otherwise NOT_EVENT).  UK summer: 21:45 is the real run;
                                      UK winter: 22:45 is the real run (21:45 = London 13:45 is early).  The process runs until 16:00 London (about 23:00 / 00:00 local).

  F1_SpreadSample Mon-Fri 04:57-09:57 hourly : LOGGING ONLY, always dry run (no --orders even with -Orders): SPREAD_SAMPLE for 5 pairs at server 00:00:20-04:00:20, plus the candidate times 00:10:20 and 00:30:20
                                      (the 05:57 / 04:57 run, which starts just before 00:00:20 server, chains 00:00:20 -> 00:10:20 -> 00:30:20 in one process).
  F1_ShadowX    9 weekly triggers : LOGGING ONLY, always dry run (no --orders even with -Orders; the job has no order path): shadow X2 (gotobi, USDJPY, 23:00 -> 00:55 UTC and 00:55:30 -> 01:30 UTC) and X3
                                      (EURUSD, 07:00 -> 13:00 and 13:00 -> 20:45 London) plus their 60 s spread samples.  MYT (UTC+8, no DST): the UTC events are fixed (Mon-Fri 06:58, 08:53, 09:28); London 07:00 / 13:00 are
                                      14:00 / 20:00 MYT in UK summer and 15:00 / 21:00 in winter (triggers 13:57, 14:57 and 19:57, 20:57); London 20:45 is 03:45 / 04:45 MYT the next day (triggers 03:42, 04:42 Tue-Sat).
                                      Each trigger waits at most 10 minutes for its target, otherwise NOT_YET; idempotent.  Register it alone with -ShadowXOnly.
  F1_WeeklyCommit Mon 10:30 : commits ONLY the dry-run signal log and the spread table (src\f1_weekly.py), no trailer, then pushes.  Register it alone with -WeeklyOnly.

Settings: runs only while the user is logged on (the MT5 terminal needs the desktop session), wakes the PC, does NOT start a second instance, and starts a missed run when the PC comes back
(the job then logs MISSED if it is too late - skipping is decided by the job, never by Task Scheduler).  TIINGO_API_KEY is read from the user's environment by the job; it is never in this file.
#>
param(
    [string]$Repo = "D:\ai_forex_bot",
    [switch]$Orders,
    [switch]$Unregister,
    [switch]$WeeklyOnly,
    [switch]$ShadowXOnly
)
$ErrorActionPreference = "Stop"
$tz = (Get-TimeZone).BaseUtcOffset.TotalHours
if ($tz -ne 8) { Write-Warning "PC time zone is UTC$tz, not UTC+8: the trigger times below are for Malaysia time. Adjust before use." }
if ($Unregister) {
    foreach ($n in "F1_Daily", "F1_Entry", "F1_S2", "F1_SpreadSample", "F1_ShadowX", "F1_WeeklyCommit") { Unregister-ScheduledTask -TaskName $n -Confirm:$false -ErrorAction SilentlyContinue }
    return
}
$py = Join-Path $Repo "venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "D:\ai_forex_bot\venv\Scripts\python.exe" }     # a worktree has no venv of its own
$script = Join-Path $Repo "src\f1_jobs.py"
$flag = "--i-understand-this-trades"
$ordersArg = if ($Orders) { " --orders" } else { "" }
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
function New-F1Settings([int]$hours) {
    New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours $hours)
}
function New-ShadowXTask {
    $a = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" shadowx $flag" -WorkingDirectory $Repo      # never --orders
    $d5 = "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"
    $d5b = "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"
    $tr = @()
    foreach ($t in "06:58", "08:53", "09:28", "13:57", "14:57", "19:57", "20:57") { $tr += New-ScheduledTaskTrigger -Weekly -DaysOfWeek $d5 -At $t }
    foreach ($t in "03:42", "04:42") { $tr += New-ScheduledTaskTrigger -Weekly -DaysOfWeek $d5b -At $t }
    Register-ScheduledTask -TaskName "F1_ShadowX" -Action $a -Trigger $tr -Settings (New-F1Settings 1) -Principal $principal -Force | Out-Null
}
$weekly = New-ScheduledTaskAction -Execute $py -Argument "`"$(Join-Path $Repo 'src\f1_weekly.py')`"" -WorkingDirectory $Repo
if ($WeeklyOnly) {
    Register-ScheduledTask -TaskName "F1_WeeklyCommit" -Action $weekly -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "10:30") -Settings (New-F1Settings 1) -Principal $principal -Force | Out-Null
    Write-Output "Registered F1_WeeklyCommit only"
    return
}
if ($ShadowXOnly) {
    New-ShadowXTask
    Write-Output "Registered F1_ShadowX only (always dry run)"
    return
}
$daily = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" daily $flag$ordersArg" -WorkingDirectory $Repo
$entry = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" entry $flag$ordersArg" -WorkingDirectory $Repo
$s2 = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" s2 $flag$ordersArg" -WorkingDirectory $Repo
$spr = New-ScheduledTaskAction -Execute $py -Argument "`"$script`" spreads $flag" -WorkingDirectory $Repo     # never --orders: logging only, always the dry-run logs
$days6 = "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"
$days5 = "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"
$tDaily = @((New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days6 -At "04:55"), (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days6 -At "05:55"))
$tEntry = @((New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days5 -At "05:55"), (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days5 -At "06:55"))
$tS2 = @((New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days5 -At "21:45"), (New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days5 -At "22:45"))
Register-ScheduledTask -TaskName "F1_Daily" -Action $daily -Trigger $tDaily -Settings (New-F1Settings 1) -Principal $principal -Force | Out-Null
Register-ScheduledTask -TaskName "F1_Entry" -Action $entry -Trigger $tEntry -Settings (New-F1Settings 2) -Principal $principal -Force | Out-Null
# F1_SpreadSample: SPREAD_SAMPLE at server 00:00:20-04:00:20 each weekday.  Server = MYT - 6h (UK winter) / MYT - 5h (UK summer), so the targets are 06:00:20-10:00:20 MYT in winter and 05:00:20-09:00:20 in summer.
# Hourly triggers at :57 from 04:57 to 09:57 (not :55, so it does not connect at the same second as the other jobs); each trigger waits at most 10 minutes for the next target, otherwise NOT_YET.
$tSpr = foreach ($h in 4..9) { New-ScheduledTaskTrigger -Weekly -DaysOfWeek $days5 -At ("{0:00}:57" -f $h) }
Register-ScheduledTask -TaskName "F1_SpreadSample" -Action $spr -Trigger @($tSpr) -Settings (New-F1Settings 1) -Principal $principal -Force | Out-Null
Register-ScheduledTask -TaskName "F1_WeeklyCommit" -Action $weekly -Trigger (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "10:30") -Settings (New-F1Settings 1) -Principal $principal -Force | Out-Null
Register-ScheduledTask -TaskName "F1_S2" -Action $s2 -Trigger $tS2 -Settings (New-F1Settings 3) -Principal $principal -Force | Out-Null
New-ShadowXTask
Write-Output ("Registered F1_Daily, F1_Entry, F1_S2, F1_SpreadSample and F1_ShadowX (always dry run) for {0} ({1})" -f $Repo, $(if ($Orders) { "DEMO ORDERS" } else { "DRY RUN: order_check only" }))
