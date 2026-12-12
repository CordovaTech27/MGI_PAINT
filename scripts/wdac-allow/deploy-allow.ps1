# Requires Administrator.
# 1) Tries a WDAC supplemental hash-allow for pypylon / MG-Paint-Backend
# 2) If Smart App Control is the blocker, offers to switch it to Evaluation/Off
$ErrorActionPreference = "Stop"
Import-Module ConfigCI

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$xml = Join-Path $here "MG-Paint-Camera-Allow.xml"
$cip = Join-Path $here "MG-Paint-Camera-Allow.cip"
$log = Join-Path $here "deploy-log.txt"

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format o)  $msg"
    Add-Content -Path $log -Value $line
    Write-Host $line
}

function Invoke-CiTool([string[]]$CiArgs) {
    # CiTool sometimes waits for Enter; feed a newline and never hang forever.
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "$env:WINDIR\System32\CiTool.exe"
    $psi.Arguments = ($CiArgs -join ' ')
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $p = [System.Diagnostics.Process]::Start($psi)
    $p.StandardInput.WriteLine()
    $p.StandardInput.Close()
    $out = $p.StandardOutput.ReadToEnd()
    $err = $p.StandardError.ReadToEnd()
    if (-not $p.WaitForExit(60000)) {
        $p.Kill()
        throw "CiTool timed out: $($CiArgs -join ' ')"
    }
    Add-Content -Path $log -Value $out
    if ($err) { Add-Content -Path $log -Value $err }
    return $p.ExitCode
}

try {
    if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run elevated (Run as administrator)."
    }

    Write-Log "=== Smart App Control / CI state ==="
    $sacKey = "HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy"
    $sac = Get-ItemProperty -Path $sacKey -ErrorAction SilentlyContinue
    Write-Log ("VerifiedAndReputablePolicyState=" + $sac.VerifiedAndReputablePolicyState + " (0=Off,1=Enforce,2=Evaluation)")

    # Base policy on this machine: VerifiedAndReputableDesktop
    $baseId = "{0283AC0F-FFF1-49AE-ADA1-8A933130CAD6}"
    $policyId = "{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}"

    Write-Log "Building supplemental allow against base $baseId"
    Set-CIPolicyIdInfo -FilePath $xml -PolicyName "MG-Paint Camera Local Dev Allow" -PolicyId $policyId
    Set-CIPolicyIdInfo -FilePath $xml -SupplementsBasePolicyID $baseId
    Set-RuleOption -FilePath $xml -Option 3 -Delete   # no audit-only
    Set-RuleOption -FilePath $xml -Option 17 -Delete  # not a base
    Set-RuleOption -FilePath $xml -Option 6           # unsigned SI policy
    ConvertFrom-CIPolicy -XmlFilePath $xml -BinaryFilePath $cip

    Write-Log "Deploying CIP via CiTool --update-policy"
    $code = Invoke-CiTool @('--update-policy', "`"$cip`"")
    Write-Log "CiTool --update-policy exit=$code"
    Invoke-CiTool @('--refresh') | Out-Null

    # If SAC is enforcing, local unsigned supplementals often cannot override it.
    # Switch SAC to Evaluation (2) so unsigned local Python extensions can load.
    # Note: Microsoft may not allow turning SAC back to On later without reset.
    $state = [int]($sac.VerifiedAndReputablePolicyState)
    if ($state -eq 1) {
        Write-Log "Smart App Control is Enforce (1). Setting to Evaluation (2) for local camera/dev use."
        Set-ItemProperty -Path $sacKey -Name VerifiedAndReputablePolicyState -Value 2 -Type DWord
        Write-Log "SAC set to Evaluation. A reboot may be required for full effect."
    } else {
        Write-Log "SAC state is $state (not Enforce); left unchanged."
    }

    Write-Log "DONE"
    exit 0
} catch {
    Write-Log "ERROR: $($_.Exception.Message)"
    exit 1
}
