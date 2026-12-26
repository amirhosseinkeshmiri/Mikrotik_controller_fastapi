!macro customUnInstall
  ${IfNot} ${isUpdated}
    nsExec::ExecToLog '"$SYSDIR\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "if (Get-NetFirewallRule -Name MikroTikHotSpotManager-MNDP-5678 -ErrorAction SilentlyContinue) { Start-Process -FilePath $\'$SYSDIR\WindowsPowerShell\v1.0\powershell.exe$\' -Verb RunAs -Wait -ArgumentList $\'-NoProfile -NonInteractive -Command Remove-NetFirewallRule -Name MikroTikHotSpotManager-MNDP-5678$\' }"'
    Pop $0
  ${EndIf}
!macroend
