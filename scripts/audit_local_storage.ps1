# Read-only, sanitized Windows storage/security audit for MyAudioSources.
# Run elevated for complete visibility. Does not read config contents or change settings.
$ErrorActionPreference = 'Stop'
$root = 'M:\MyAudioSources'
$volume = 'M:'
$taskName = 'MyAudioSources Local Agent'
$report = [ordered]@{ schema_version = 1; timestamp_utc = [DateTime]::UtcNow.ToString('o') }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$report.elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

try {
    $v = Get-BitLockerVolume -MountPoint $volume
    $report.bitlocker = [ordered]@{
        protection = [string]$v.ProtectionStatus
        volume_status = [string]$v.VolumeStatus
        encryption_percent = $v.EncryptionPercentage
        lock_status = [string]$v.LockStatus
        auto_unlock = $v.AutoUnlockEnabled
    }
} catch { $report.bitlocker = @{ status = 'unavailable' } }

try {
    $v = Get-Volume -DriveLetter M
    $report.volume = [ordered]@{
        filesystem = [string]$v.FileSystem
        size_gib = [Math]::Round($v.Size / 1GB, 2)
        free_gib = [Math]::Round($v.SizeRemaining / 1GB, 2)
    }
} catch { $report.volume = @{ status = 'unavailable' } }

# Only inspect these known project directories; do not recursively enumerate drives.
$report.directories = @()
$rootSafe = $false
foreach ($relative in @('', 'agent', 'watchdog', 'archives', 'recovery', 'learning', 'diagnostics', 'repairs', 'sync-queue', 'temp', 'catalog')) {
    $label = if ($relative) { $relative } else { 'root' }
    $path = if ($relative) { Join-Path $root $relative } else { $root }
    $entry = [ordered]@{ directory = $label }
    if ($relative -and -not $rootSafe) {
        $entry.status = 'skipped_unsafe_root'
        $report.directories += $entry
        continue
    }
    try {
        if (-not (Test-Path -LiteralPath $path -PathType Container)) {
            $entry.status = 'absent'
        } else {
            $item = Get-Item -LiteralPath $path -Force
            $entry.reparse_point = [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
            if ($entry.reparse_point) {
                $entry.status = 'reparse_point'
            } else {
                $acl = Get-Acl -LiteralPath $path
                $entry.status = 'inspected'
                $entry.inheritance_disabled = $acl.AreAccessRulesProtected
                $broad = @('S-1-1-0','S-1-5-11','S-1-5-32-545','S-1-5-32-546')
                $entry.broad_allow_aces = @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]) |
                    Where-Object { $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Value -in $broad }).Count
                # An ACE count is not an effective-access calculation.
                if (-not $relative) { $rootSafe = $true }
            }
        }
    } catch { $entry.status = 'unavailable' }
    $report.directories += $entry
}

try {
    $task = Get-ScheduledTask -TaskName $taskName -TaskPath '\'
    $sid = $null
    try {
        if ($task.Principal.UserId -match '^S-1-') { $sid = $task.Principal.UserId }
        else { $sid = (New-Object Security.Principal.NTAccount($task.Principal.UserId)).Translate([Security.Principal.SecurityIdentifier]).Value }
    } catch {}
    $kind = if ($sid -eq 'S-1-5-18') { 'system' } elseif ($sid -eq 'S-1-5-19' -or $sid -eq 'S-1-5-20') { 'built_in_service' } elseif ($sid -eq $identity.User.Value) { 'current_user' } elseif ($sid) { 'other_account' } else { 'unknown' }
    $report.task = [ordered]@{
        status = [string]$task.State
        principal_kind = $kind
        run_level = [string]$task.Principal.RunLevel
        logon_type = [string]$task.Principal.LogonType
    }
} catch { $report.task = @{ status = 'unavailable' } }

try {
    $profiles = Get-NetFirewallProfile -PolicyStore ActiveStore
    $report.firewall_profiles = @($profiles | ForEach-Object {
        [ordered]@{ name = [string]$_.Name; enabled = [bool]$_.Enabled; inbound = [string]$_.DefaultInboundAction; outbound = [string]$_.DefaultOutboundAction }
    })
} catch { $report.firewall_profiles = @{ status = 'unavailable' } }

try {
    # Check direct and ancestor shares that could include the project, plus subfolder shares.
    # Administrative shares are reported separately, not treated as ordinary public shares.
    $shares = @(Get-SmbShare | Where-Object {
        if (-not $_.Path) { return $false }
        $p = $_.Path.TrimEnd('\')
        $root.Equals($p,[StringComparison]::OrdinalIgnoreCase) -or
            $root.StartsWith($p + '\',[StringComparison]::OrdinalIgnoreCase) -or
            $p.StartsWith($root + '\',[StringComparison]::OrdinalIgnoreCase)
    })
    $report.smb = [ordered]@{
        project_related_normal_shares = @($shares | Where-Object { -not $_.Special }).Count
        project_related_special_shares = @($shares | Where-Object { $_.Special }).Count
    }
} catch { $report.smb = @{ status = 'unavailable' } }

try {
    # Only inspect processes matching the known project script paths. Do not expose
    # command lines, port numbers, process IDs, usernames or credential values.
    $agentProcesses = @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($root + '\agent\',[StringComparison]::OrdinalIgnoreCase) -ge 0 -and
            $_.CommandLine -match '(tray_controller|myaudiosources_agent)\.py' })
    $ids = @($agentProcesses | ForEach-Object { $_.ProcessId })
    $report.agent_network = [ordered]@{
        matching_process_count = $ids.Count
        tcp_listener_count = @(Get-NetTCPConnection -State Listen | Where-Object { $_.OwningProcess -in $ids }).Count
        udp_endpoint_count = @(Get-NetUDPEndpoint | Where-Object { $_.OwningProcess -in $ids }).Count
    }
} catch { $report.agent_network = @{ status = 'unavailable' } }

$report.limitations = @('No effective access test performed', 'No remote firewall reachability test performed', 'No credential or recovery key read', 'No settings changed')
$report | ConvertTo-Json -Depth 6
