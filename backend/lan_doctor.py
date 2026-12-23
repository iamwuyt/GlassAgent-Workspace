"""Tìm lý do điện thoại không vào được cầu nối: khác dải mạng, mạng đang để Public hoặc tường lửa Windows chặn cổng.

Chỉ mở cổng cho hồ sơ mạng Riêng (Private), không bao giờ mở cho mạng công cộng.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import socket
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional

RunPs = Callable[[str, float], str]

_CHECK = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ips = Get-NetIPAddress -AddressFamily IPv4
$nets = @(Get-NetConnectionProfile | ForEach-Object {
  $i = $_.InterfaceIndex
  @{ name = $_.Name; category = $_.NetworkCategory.ToString(); ips = @($ips | Where-Object { $_.InterfaceIndex -eq $i } | ForEach-Object { $_.IPAddress }) }
})
$rules = @(Get-NetFirewallRule -DisplayName '__RULE__') + @(Get-NetFirewallApplicationFilter -Program '__EXE__' | Get-NetFirewallRule)
$rules = @($rules | Where-Object { $_ -and $_.Direction.ToString() -eq 'Inbound' -and $_.Enabled.ToString() -eq 'True' } | ForEach-Object {
  @{ action = $_.Action.ToString(); profile = $_.Profile.ToString() }
})
@{ nets = $nets; rules = $rules; firewall = (Get-NetFirewallProfile -Name Private).Enabled.ToString() } | ConvertTo-Json -Depth 5 -Compress
"""

# Bấm "Hủy" ở câu hỏi của Windows sẽ tạo quy tắc CHẶN cho GlassAgent, và chặn luôn thắng cho phép.
# Vì vậy phải gỡ phần chặn trên mạng Riêng; phần chặn trên mạng công cộng giữ nguyên.
_OPEN = r"""
$ErrorActionPreference = 'SilentlyContinue';
Get-NetFirewallApplicationFilter -Program '__EXE__' | Get-NetFirewallRule |
Where-Object { $_.Direction.ToString() -eq 'Inbound' -and $_.Action.ToString() -eq 'Block' } | ForEach-Object {
$p = $_.Profile.ToString();
$keep = @($(if ($p -eq 'Any') { 'Domain', 'Public' } else { $p -split ',\s*' }) | Where-Object { $_ -ne 'Private' });
if ($keep.Count) { $_ | Set-NetFirewallRule -Profile $keep } else { $_ | Disable-NetFirewallRule } };
Remove-NetFirewallRule -DisplayName '__RULE__';
New-NetFirewallRule -DisplayName '__RULE__' -Direction Inbound -Action Allow -Profile Private -Protocol TCP -LocalPort __PORT__,__TLS__ | Out-Null;
New-NetFirewallRule -DisplayName '__RULE__' -Direction Inbound -Action Allow -Profile Private -Protocol UDP -LocalPort __UDP__ | Out-Null
"""


def rule_name(port: int) -> str:
    return f"GlassAgent LAN {int(port)}"


def commands(port: int) -> List[str]:
    """Lệnh mở cổng để người dùng tự chạy: kết nối thường, kết nối mã hóa (cổng+2) và tìm PC (UDP cổng+1)."""
    head = f'netsh advfirewall firewall add rule name="{rule_name(port)}" dir=in action=allow'
    return [
        f"{head} protocol=TCP localport={int(port)},{int(port) + 2} profile=private",
        f"{head} protocol=UDP localport={int(port) + 1} profile=private",
    ]


def _fill(script: str, port: int) -> str:
    exe = sys.executable.replace("'", "''")
    values = {"__RULE__": rule_name(port), "__EXE__": exe, "__PORT__": str(port), "__UDP__": str(port + 1), "__TLS__": str(port + 2)}
    for name, value in values.items():
        script = script.replace(name, value)
    return script


def _run_ps(script: str, timeout: float) -> str:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        capture_output=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", "replace")[:300] or f"mã {done.returncode}")
    return done.stdout.decode("utf-8", "replace")


def _on_private(profile: str) -> bool:
    return profile == "Any" or "Private" in profile


def _verdict(raw: Dict[str, Any], host: str) -> Dict[str, str]:
    nets = raw.get("nets") or []
    net = next((n for n in nets if host and host in (n.get("ips") or [])), nets[0] if nets else None)
    rules = [r for r in raw.get("rules") or [] if _on_private(str(r.get("profile")))]
    network = "unknown" if not net else "public" if net.get("category") == "Public" else "private"
    if raw.get("firewall") == "False":
        firewall = "open"
    elif any(r.get("action") == "Block" for r in rules):
        firewall = "blocked"
    else:
        firewall = "open" if any(r.get("action") == "Allow" for r in rules) else "blocked"
    return {"network": network, "network_name": str((net or {}).get("name") or ""), "firewall": firewall}


def check(port: int, host: str, run_ps: RunPs = _run_ps, platform: str = sys.platform) -> Dict[str, Any]:
    out: Dict[str, Any] = {"supported": platform == "win32", "port": port, "commands": commands(port)}
    if not out["supported"]:
        return out
    try:
        return {**out, **_verdict(json.loads(run_ps(_fill(_CHECK, port), 25.0)), host)}
    except Exception:
        return {**out, "network": "unknown", "network_name": "", "firewall": "unknown"}


def lan_masks() -> Dict[str, str]:
    """Mặt nạ mạng của từng IPv4 trên máy này."""
    try:
        import psutil  # type: ignore

        return {a.address: a.netmask for addrs in psutil.net_if_addrs().values() for a in addrs if a.family == socket.AF_INET and a.netmask}
    except Exception:
        return {}


def lan_address(remote: str) -> str:
    """IPv4 nội bộ trong "ip:cổng" của điện thoại; rỗng nếu là chính máy này hoặc địa chỉ ngoài Internet."""
    try:
        ip = ipaddress.IPv4Address(remote.rsplit(":", 1)[0])
    except ValueError:
        return ""
    return str(ip) if ip.is_private and not ip.is_loopback and not ip.is_unspecified else ""


def subnet(hosts: List[str], phone: Optional[Dict[str, str]], masks: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """So dải mạng của PC với nơi điện thoại đứng ở lần nối gần nhất.

    Điện thoại dùng 5G hay Wi-Fi khác thì không gọi được tới PC, nên PC chỉ biết địa chỉ cũ;
    app trên điện thoại tự so địa chỉ hiện tại và báo chính xác hơn.
    """
    ip = str((phone or {}).get("ip") or "")
    out = {"mismatch": False, "pc_ip": hosts[0] if hosts else "", "phone_ip": ip, "phone_name": str((phone or {}).get("name") or "")}
    if not ip or not hosts:
        return out
    known = lan_masks() if masks is None else masks
    try:
        nets = [ipaddress.IPv4Network(f"{h}/{known.get(h) or '255.255.255.0'}", strict=False) for h in hosts]
        return {**out, "mismatch": not any(ipaddress.IPv4Address(ip) in net for net in nets)}
    except ValueError:
        return out


def open_port(port: int, run_ps: RunPs = _run_ps) -> None:
    """Hiện câu hỏi quyền quản trị của Windows rồi mở cổng. Báo RuntimeError nếu người dùng từ chối."""
    # Lệnh nằm gọn trên một dòng và không có dấu nháy kép, để Windows chuyển nguyên vẹn sang tiến trình quản trị.
    inner = " ".join(_fill(_OPEN, port).split()).replace("'", "''")
    try:
        run_ps(
            "$ErrorActionPreference = 'Stop'; Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
            f"-ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command \"{inner}\"'",
            120.0,
        )
    except Exception as exc:
        raise RuntimeError("Chưa mở được cổng. Hãy bấm lại và chọn Có khi Windows hỏi quyền quản trị.") from exc
