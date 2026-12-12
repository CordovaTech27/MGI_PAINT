$ErrorActionPreference = "Stop"
$path = "HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy"
$before = (Get-ItemProperty $path).VerifiedAndReputablePolicyState
Set-ItemProperty -Path $path -Name VerifiedAndReputablePolicyState -Value 2 -Type DWord
$after = (Get-ItemProperty $path).VerifiedAndReputablePolicyState
"BEFORE=$before AFTER=$after (0=Off 1=Enforce 2=Evaluation)" | Set-Content "c:\MG-PAINT-V2\MG-PAINT\MGI_Paint\scripts\wdac-allow\sac-result.txt"
# Also try deploying the CIP supplemental
$cip = "c:\MG-PAINT-V2\MG-PAINT\MGI_Paint\scripts\wdac-allow\MG-Paint-Camera-Allow.cip"
if (Test-Path $cip) {
  $p = Start-Process -FilePath "$env:WINDIR\System32\CiTool.exe" -ArgumentList "--update-policy `"$cip`"" -PassThru -WindowStyle Hidden
  if (-not $p.WaitForExit(30000)) { $p.Kill() }
  "CiToolExit=$($p.ExitCode)" | Add-Content "c:\MG-PAINT-V2\MG-PAINT\MGI_Paint\scripts\wdac-allow\sac-result.txt"
}
