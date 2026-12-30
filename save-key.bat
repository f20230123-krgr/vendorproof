@echo off
rem Copy your Gemini key in Google AI Studio, then double-click this file. The key is never shown or written to this folder.
powershell -NoProfile -Command "$k = (Get-Clipboard -Raw); if ($k) { $k = $k.Trim() }; if ($k -match '^[A-Za-z0-9_.\-]{30,200}$') { [Environment]::SetEnvironmentVariable('LLM_API_KEY', $k, 'User'); Set-Clipboard -Value ' '; Write-Host 'Saved. Close the app window and double-click start.bat again.' } else { Write-Host 'That does not look like a key. Click the copy icon next to the key, then try again.' }"
pause
