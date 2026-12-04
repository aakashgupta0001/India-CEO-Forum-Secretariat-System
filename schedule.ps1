# Register Windows scheduled tasks: reminders, Monday digest and daily backup.
# They run while you are signed in to Windows.
$ErrorActionPreference = "Stop"
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$manage = Join-Path $PSScriptRoot "manage.py"
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable

function Register-ForumTask($name, $arguments, $trigger) {
    $action = New-ScheduledTaskAction -Execute $py -Argument "`"$manage`" $arguments" -WorkingDirectory $PSScriptRoot
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
    Write-Host "Scheduled: $name"
}

Register-ForumTask "Forum reminders" "send_reminders" (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday -At 9am)
Register-ForumTask "Forum weekly digest" "send_reminders --digest" (New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 9am)
if ([Environment]::GetEnvironmentVariable("FORUM_IMAP_HOST", "User")) {
    Register-ForumTask "Forum mail intake" "fetch_mail" (New-ScheduledTaskTrigger -Once -At 8am -RepetitionInterval (New-TimeSpan -Minutes 30))
}
Register-ForumTask "Forum backup" "backup" (New-ScheduledTaskTrigger -Daily -At 1pm)
