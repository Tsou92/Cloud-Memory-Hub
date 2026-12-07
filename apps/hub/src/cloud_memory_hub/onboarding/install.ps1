param(
    [Parameter(Mandatory=$true)][string]$Link,
    [Parameter(Mandatory=$true)][ValidateSet('claude','codex','opencode','hermes','workbuddy','antigravity','t3-code','generic','installed')][string]$Agent
)
$ErrorActionPreference = 'Stop'
$cmhOrigin = __CMH_ORIGIN_POWERSHELL__
$cmhScriptSha = '__CMH_CONNECT_SHA256__'
$cmhTemp = Join-Path ([IO.Path]::GetTempPath()) ('cmh-connect-' + [Guid]::NewGuid().ToString('N'))
$cmhFailure = $false
$cmhStage = 'component_download'
function Get-CmhOsArchitecture {
    $native = $env:PROCESSOR_ARCHITEW6432
    if (-not $native) { $native = $env:PROCESSOR_ARCHITECTURE }
    switch ($native) {
        'AMD64' { return 'X64' }
        'ARM64' { return 'Arm64' }
        default { return [string][Runtime.InteropServices.RuntimeInformation]::OSArchitecture }
    }
}
$cmhArch = Get-CmhOsArchitecture
$cmhDevice = $cmhArch -eq 'X64' -and $Link.EndsWith('&mode=device') -and
    $Agent -in @('installed', 'claude', 'codex', 'opencode', 'hermes')
__CMH_HUB_POWERSHELL_FETCH__
function Get-CmhPrivatePythonDirectory([string]$base = [Environment]::GetFolderPath('LocalApplicationData')) {
    if (-not $base -or -not [IO.Path]::IsPathRooted($base)) { throw 'runtime_path_invalid' }
    $path = Join-Path (Join-Path $base 'CloudMemoryHub') 'python'
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $privateAccess = [Security.AccessControl.FileSystemAccessRule]::new(
        $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    foreach ($item in @($base, (Split-Path -Parent $path), $path)) {
        $created = -not (Test-Path -LiteralPath $item)
        if ($created) {
            New-Item -ItemType Directory -Path $item | Out-Null
        }
        $info = Get-Item -LiteralPath $item -Force
        if (-not $info.PSIsContainer -or ($info.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'runtime_path_invalid'
        }
        if ($created -and $item -eq $path) {
            $acl = Get-Acl -LiteralPath $item
            $acl.SetOwner($sid)
            $acl.SetAccessRuleProtection($true, $false)
            $acl.AddAccessRule($privateAccess)
            Set-Acl -LiteralPath $item -AclObject $acl
        }
    }
    $acl = Get-Acl -LiteralPath $path
    $rules = @($acl.Access)
    if (-not $acl.AreAccessRulesProtected -or $rules.Count -eq 0) { throw 'runtime_permissions_invalid' }
    foreach ($rule in $rules) {
        if ($rule.AccessControlType -ne 'Allow' -or
            $rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) {
            throw 'runtime_permissions_invalid'
        }
    }
    $owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
    if ($owner -ne $sid.Value) {
        # Older runs under an elevated token could leave an empty private directory owned by Administrators.
        if ($owner -ne 'S-1-5-32-544' -or $rules.Count -ne 1 -or
            $rules[0].FileSystemRights -ne $privateAccess.FileSystemRights -or
            $rules[0].InheritanceFlags -ne $privateAccess.InheritanceFlags -or
            $rules[0].PropagationFlags -ne $privateAccess.PropagationFlags -or
            (Get-ChildItem -LiteralPath $path -Force | Select-Object -First 1)) {
            throw 'runtime_permissions_invalid'
        }
        $acl.SetOwner($sid)
        Set-Acl -LiteralPath $path -AclObject $acl
        if ((Get-Acl -LiteralPath $path).GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) {
            throw 'runtime_permissions_invalid'
        }
    }
    return $path
}
function Invoke-CmhConnector {
    param([string]$Executable, [string[]]$Arguments, [string]$Invitation, [ref]$ExitCode)
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $Executable
    $start.UseShellExecute = $false
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $utf8 = [Text.UTF8Encoding]::new($false)
    if ($start.PSObject.Properties['StandardInputEncoding']) { $start.StandardInputEncoding = $utf8 }
    $start.StandardOutputEncoding = $utf8
    $start.StandardErrorEncoding = $utf8
    if ($start.PSObject.Properties['ArgumentList']) {
        foreach ($argument in $Arguments) { $start.ArgumentList.Add($argument) }
    } else {
        # .NET Framework takes a Windows command line. Preserve quotes and backslashes.
        $start.Arguments = ($Arguments | ForEach-Object {
            '"' + ($_ -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
        }) -join ' '
    }
    $child = [Diagnostics.Process]::Start($start)
    try {
        $stdout = $child.StandardOutput.ReadLineAsync()
        $stderr = $child.StandardError.ReadLineAsync()
        # A private byte stream is independent of the PowerShell host's input encoding.
        $bytes = $utf8.GetBytes($Invitation + "`n")
        $pipe = $child.StandardInput.BaseStream
        $pipe.Write($bytes, 0, $bytes.Length)
        $pipe.Dispose()
        while ($null -ne $stdout -or $null -ne $stderr) {
            $pending = @($stdout, $stderr).Where({ $null -ne $_ })
            $completed = $pending[[Threading.Tasks.Task]::WaitAny([Threading.Tasks.Task[]]$pending)]
            $line = $completed.GetAwaiter().GetResult()
            if ($completed -eq $stdout) {
                $stdout = $null
                if ($null -ne $line) {
                    Write-Output $line
                    $stdout = $child.StandardOutput.ReadLineAsync()
                }
            } else {
                $stderr = $null
                if ($null -ne $line) {
                    Write-Host $line
                    $stderr = $child.StandardError.ReadLineAsync()
                }
            }
        }
        $child.WaitForExit()
        $ExitCode.Value = $child.ExitCode
    } finally {
        $child.Dispose()
    }
}
try {
    New-Item -ItemType Directory -Path $cmhTemp | Out-Null
    $cmhScript = Join-Path $cmhTemp 'connect.py'
    Get-CmhHubFile -Uri ($cmhOrigin + '/hub/connect.py') -OutFile $cmhScript
    $cmhStage = 'checksum_read'
    $cmhActualSha = (Get-FileHash -Algorithm SHA256 -LiteralPath $cmhScript).Hash.ToLowerInvariant()
    $cmhStage = 'checksum_compare'
    if ($cmhActualSha -ne $cmhScriptSha) {
        throw 'component_checksum_mismatch'
    }
    $cmhStage = 'python_probe'
    $cmhPython = $null
    $cmhCheck = 'import sys; raise SystemExit(sys.version_info < (3, 11))'
    if ($cmhDevice) { $cmhCheck = 'import sys; raise SystemExit(sys.version_info[:2] != (3, 12))' }
    foreach ($cmhCandidate in @('python3.12', 'python3', 'python')) {
        $cmhExecutable = Get-Command $cmhCandidate -ErrorAction SilentlyContinue
        if ($cmhExecutable -and $cmhExecutable.Source -notlike '*\WindowsApps\*') {
            $cmhProbePassed = $false
            $cmhProbePreference = $ErrorActionPreference
            try {
                # PS 5.1 turns native stderr into ErrorRecords; a failed candidate
                # must not prevent trying the next interpreter.
                $ErrorActionPreference = 'Continue'
                & $cmhExecutable.Source -I -c $cmhCheck 2>$null
                $cmhProbePassed = $? -and $LASTEXITCODE -eq 0
            } catch { $cmhProbePassed = $false }
            finally { $ErrorActionPreference = $cmhProbePreference }
            if ($cmhProbePassed) { $cmhPython = $cmhExecutable.Source; break }
        }
    }
    $cmhConnectArgs = @('-I', $cmhScript, '--link-stdin', '--agent', $Agent)
    $cmhExit = 1
    if ($cmhPython) {
        $cmhStage = 'python_run'
        Invoke-CmhConnector $cmhPython $cmhConnectArgs $Link ([ref]$cmhExit)
    } else {
        $cmhStage = 'runtime_prepare'
        # Avoid PowerShell 5.1 repainting progress for every block of the runtime archive.
        $ProgressPreference = 'SilentlyContinue'
        switch ($cmhArch) {
            'X64' { $cmhTarget = 'x86_64-pc-windows-msvc'; $cmhUvSha = '4c4d49d8738847d9b71ba319e49a5688c93eac0fe6204b1df24e98528dddf39a' } # pragma: allowlist secret
            'Arm64' { $cmhTarget = 'aarch64-pc-windows-msvc'; $cmhUvSha = '724279317fee6e5fa8ad1908e4eba2bbe764ef1ece5b3f4597927b62b1fe562a' } # pragma: allowlist secret
            default { throw 'platform_unsupported' }
        }
        Write-Host '正在准备一次性连接环境，无需管理员权限。'
        $cmhArchive = Join-Path $cmhTemp 'uv.zip'
        Invoke-WebRequest -UseBasicParsing -Uri ('https://github.com/astral-sh/uv/releases/download/0.12.5/uv-' + $cmhTarget + '.zip') -OutFile $cmhArchive -TimeoutSec 180
        if ((Get-FileHash -Algorithm SHA256 -LiteralPath $cmhArchive).Hash.ToLowerInvariant() -ne $cmhUvSha) {
            throw 'runtime_checksum_mismatch'
        }
        Expand-Archive -LiteralPath $cmhArchive -DestinationPath (Join-Path $cmhTemp 'uv')
        $cmhUv = Join-Path $cmhTemp 'uv\uv.exe'
        # Process-scoped environment is restored even when preparation fails.
        $cmhOldCache = $env:UV_CACHE_DIR
        $cmhOldPython = $env:UV_PYTHON_INSTALL_DIR
        try {
            $env:UV_CACHE_DIR = Join-Path $cmhTemp 'cache'
            $env:UV_PYTHON_INSTALL_DIR = Join-Path $cmhTemp 'python'
            if ($cmhDevice) { $env:UV_PYTHON_INSTALL_DIR = Get-CmhPrivatePythonDirectory }
            $cmhUvArgs = @('run', '--no-project', '--no-config', '--no-env-file', '--isolated',
                '--managed-python', '--python', '3.12.13', '--no-progress', 'python')
            Invoke-CmhConnector $cmhUv ($cmhUvArgs + $cmhConnectArgs) $Link ([ref]$cmhExit)
        } finally {
            $env:UV_CACHE_DIR = $cmhOldCache
            $env:UV_PYTHON_INSTALL_DIR = $cmhOldPython
        }
    }
    if ($cmhExit -ne 0) { throw 'connection_incomplete' }
} catch {
    # Never echo the exception, invocation, URL fragment or long-term credential.
    $cmhFailure = $true
    if ($cmhStage -in @('component_download','checksum_read','checksum_compare','python_probe','python_run','runtime_prepare')) {
        [Console]::Error.WriteLine('cmh_connect_stage=' + $cmhStage)
        [Console]::Error.WriteLine('cmh_error_type=' + $_.Exception.GetType().FullName)
    }
} finally {
    if (Test-Path -LiteralPath $cmhTemp) { Remove-Item -LiteralPath $cmhTemp -Recurse -Force }
}
if ($cmhFailure) {
    $global:LASTEXITCODE = 1
    throw [System.InvalidOperationException]::new('连接未完成。请按上方提示处理，已保存的配对进度会保留。')
}
$global:LASTEXITCODE = 0
