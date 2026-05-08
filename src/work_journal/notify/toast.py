"""Rung 2: Windows toast notification via PowerShell + Windows.UI.Notifications.

The notify ladder originally had Teams Notes-to-Self as rung 1 (active push) →
OneDrive FAILURE-*.md as rung 2 (passive). After the 2026-05-08 auth pivot,
Teams is permanently unavailable (az's Graph token lacks Chat.ReadWrite). This
rung restores an active push surface without any extra auth or external service.

Implementation: subprocess to `powershell.exe -NoProfile -Command -` with an
inline script that loads `[Windows.UI.Notifications.ToastNotificationManager,
Windows.UI.Notifications, ContentType=WindowsRuntime]` (built into Win10/11,
no module install) and shows a basic generic toast. Title and body pass via
environment variables on the subprocess — never string-interpolated into the
script, so no injection.

The toast appears under File Explorer's AUMID (`Microsoft.Windows.Computer`)
because we don't ship a registered Start Menu AUMID for work-journal — the
icon is the Computer icon, which is a cosmetic compromise we accept v1.
"""
from __future__ import annotations

import subprocess

from work_journal.notify._sanitize import sanitize_for_notification

# Inline PowerShell — uses env vars $env:WJ_TOAST_TITLE / $env:WJ_TOAST_BODY so
# nothing the caller controls gets interpolated into the script source. The
# `Microsoft.Windows.Computer` AUMID is File Explorer's well-known ID; it's
# accepted by ToastNotificationManager without registration.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$title = $env:WJ_TOAST_TITLE
$body = $env:WJ_TOAST_BODY
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$tpl = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent('ToastText02')
$xml.LoadXml($tpl.GetXml())
$texts = $xml.GetElementsByTagName('text')
$texts.Item(0).AppendChild($xml.CreateTextNode($title)) | Out-Null
$texts.Item(1).AppendChild($xml.CreateTextNode($body)) | Out-Null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Microsoft.Windows.Computer').Show($toast)
"""

POWERSHELL = "powershell.exe"
TOAST_TIMEOUT_SEC = 10.0
MAX_TOAST_BODY_CHARS = 200  # Action Center truncates further; this caps log noise


def notify_toast(error: BaseException, run_id: str) -> None:
    """Pop a Windows toast describing the failure. Raises on subprocess failure
    so the failure-notify ladder cascades to the next rung (OneDrive FAILURE-*.md)."""
    sanitized = sanitize_for_notification(str(error))
    if len(sanitized) > MAX_TOAST_BODY_CHARS:
        sanitized = sanitized[: MAX_TOAST_BODY_CHARS - 3] + "..."

    title = f"work-journal failure (run {run_id})"
    body = f"{sanitized} — see OneDrive/work-journal/FAILURE-*.md"

    proc = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", "-"],
        input=_PS_SCRIPT,
        capture_output=True,
        text=True,
        timeout=TOAST_TIMEOUT_SEC,
        check=False,
        encoding="utf-8",
        env={
            # subprocess.run(env=...) replaces the env wholesale; pass the bare
            # minimum PowerShell needs to start (PATH, SystemRoot) plus our two.
            "PATH": _safe_env("PATH", ""),
            "SystemRoot": _safe_env("SystemRoot", r"C:\Windows"),
            "WJ_TOAST_TITLE": title,
            "WJ_TOAST_BODY": body,
        },
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        raise RuntimeError(f"toast notify exit={proc.returncode}: {stderr}")


def _safe_env(key: str, default: str) -> str:
    import os
    return os.environ.get(key, default)
