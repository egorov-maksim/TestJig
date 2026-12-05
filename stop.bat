@echo off
rem Stops the hidden SmartWing app started by start-hidden.vbs.
powershell -NoProfile -Command "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'pythonw.exe' -and $_.CommandLine -like '*app.py*' }; if ($p) { $p | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; 'SmartWing stopped.' } else { 'SmartWing is not running.' }"
pause
