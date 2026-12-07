"""Run the existing outbox watcher as a limited per-user Windows logon task."""

import base64
import os
import subprocess
import sys
from pathlib import Path

from cloud_memory_hub.agent_config import AgentSettings
from cloud_memory_hub.local_outbox import OutboxError
from cloud_memory_hub.onboarding.connect import ConnectError, checked_path
from cloud_memory_hub.transport import TransportError

_REGISTER = r"""$ErrorActionPreference = 'Stop'
$name = $env:CMH_DELIVERY_TASK
$program = $env:CMH_DELIVERY_PROGRAM
$arguments = $env:CMH_DELIVERY_ARGUMENTS
$account = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$existing = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue
if ($existing) {
  $actions = @($existing.Actions)
  $principal = $existing.Principal.UserId
  if ($principal -ne $account.User.Value -and $principal -ne $account.Name) {
    # Task Scheduler can return a local account name without its computer name.
    try {
      $principalSid = [Security.Principal.NTAccount]::new($principal).Translate(
        [Security.Principal.SecurityIdentifier]).Value
    } catch { exit 3 }
    if ($principalSid -ne $account.User.Value) { exit 3 }
  }
  if ($actions.Count -ne 1 -or $actions[0].Execute -ne $program -or
      $actions[0].Arguments -cne $arguments) { exit 3 }
} else {
  $settings = @{
    MultipleInstances = 'IgnoreNew'
    AllowStartIfOnBatteries = $true
    DontStopIfGoingOnBatteries = $true
    ExecutionTimeLimit = New-TimeSpan -Seconds 0
  }
  $options = @{
    TaskName = $name
    TaskPath = '\'
    Action = New-ScheduledTaskAction -Execute $program -Argument $arguments
    Trigger = New-ScheduledTaskTrigger -AtLogOn -User $account.Name
    Principal = New-ScheduledTaskPrincipal -UserId $account.User.Value -LogonType Interactive
    Settings = New-ScheduledTaskSettingsSet @settings
  }
  Register-ScheduledTask @options | Out-Null
}
Start-ScheduledTask -TaskPath '\' -TaskName $name
"""


def start_delivery_task(config_file):
    try:
        settings = AgentSettings.from_file(config_file)
        service = settings.open()
        runner = checked_path(Path(sys.executable).with_name("pythonw.exe"))
        if not runner.is_file():
            return "unavailable"
        args = [
            "-I",
            "-m",
            "cloud_memory_hub.connector",
            "watch",
            "--connection-file",
            str(settings.connection_file),
            "--state-dir",
            str(settings.state_dir),
        ]
        if settings.known_credentials_file is not None:
            args += ["--known-credentials-file", str(settings.known_credentials_file)]
        env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
        env.update(
            CMH_DELIVERY_TASK="CloudMemoryHub-" + service.connection.device_id,
            CMH_DELIVERY_PROGRAM=str(runner),
            CMH_DELIVERY_ARGUMENTS=subprocess.list2cmdline(args),
        )
        command = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(_REGISTER.encode("utf-16-le")).decode(),
        ]
        # Registration may complete before a slow scheduler accepts the start request.
        # Reuse the same task and revalidate its owner and action on the second attempt.
        for _ in range(2):
            try:
                result = subprocess.run(
                    command,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                continue
            if result.returncode != 1:
                return "waiting" if result.returncode == 0 else "unavailable"
        return "unavailable"
    except (
        OSError,
        ValueError,
        ConnectError,
        OutboxError,
        TransportError,
        subprocess.SubprocessError,
    ):
        return "unavailable"
