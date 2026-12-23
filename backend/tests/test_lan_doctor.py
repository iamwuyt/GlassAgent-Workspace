"""Tìm lý do điện thoại không vào được PC, và ghép nối bằng địa chỉ với mã PIN."""
import asyncio
import json
import os
import ssl
import sys

import pytest
import websockets

import lan_doctor
import mobile_bridge
from test_mobile_hub import run  # noqa: F401

HOST = "192.168.1.42"


def windows(category="Private", rules=(), firewall="True"):
    raw = {"nets": [{"name": "VPN", "category": "Public", "ips": ["10.8.0.2"]}, {"name": "Home_5G", "category": category, "ips": [HOST]}],
           "rules": [{"action": a, "profile": p} for a, p in rules], "firewall": firewall}
    return lan_doctor.check(3777, HOST, lambda *_a: json.dumps(raw), "win32")


@pytest.mark.parametrize("rules,firewall,want", [
    ([], "True", "blocked"),
    ([("Allow", "Private")], "True", "open"),
    ([("Allow", "Domain, Private")], "True", "open"),
    ([("Allow", "Any")], "True", "open"),
    ([("Allow", "Public")], "True", "blocked"),
    ([("Allow", "Private"), ("Block", "Private")], "True", "blocked"),  # chặn luôn thắng
    ([("Allow", "Private"), ("Block", "Public")], "True", "open"),
    ([], "False", "open"),
])
def test_firewall_verdict(rules, firewall, want):
    assert windows(rules=rules, firewall=firewall)["firewall"] == want


def test_uses_the_network_the_phone_will_reach():
    res = windows()
    assert (res["network"], res["network_name"]) == ("private", "Home_5G")
    assert windows("Public")["network"] == "public"


def test_broken_check_says_unknown_and_other_systems_are_skipped():
    def boom(*_a):
        raise OSError("không có powershell")
    assert lan_doctor.check(3777, HOST, boom, "win32")["firewall"] == "unknown"
    assert lan_doctor.check(3777, HOST, boom, "linux")["supported"] is False


def test_only_ever_opens_the_private_profile():
    sent = []
    lan_doctor.open_port(4000, lambda script, _t: sent.append(script) or "")
    assert "-Profile Private -Protocol TCP -LocalPort 4000,4002" in sent[0]
    assert "-Profile Private -Protocol UDP -LocalPort 4001" in sent[0]
    assert all(c.endswith("profile=private") for c in lan_doctor.commands(4000))
    assert "RunAs" in sent[0] and sent[0].count('"') == 2


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"), reason="đổi tường lửa thật, chỉ chạy trên máy Windows của CI")
def test_real_windows_firewall():
    port = 41777
    lan_doctor.open_port(port)
    try:
        res = lan_doctor.check(port, "")
        assert res["firewall"] == "open", res
        shown = lan_doctor._run_ps(f"netsh advfirewall firewall show rule name='{lan_doctor.rule_name(port)}'", 30)
        assert "41777,41779" in shown and "41778" in shown and "Public" not in shown, shown
    finally:
        lan_doctor._run_ps(f"Remove-NetFirewallRule -DisplayName '{lan_doctor.rule_name(port)}'", 30)


async def ask(bridge, pin, tls=True):
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    url = f"wss://127.0.0.1:{bridge.tls_port}" if tls else f"ws://127.0.0.1:{bridge.port}"
    async with websockets.connect(f"{url}/mobile-bridge", proxy=None, ssl=ctx if tls else None) as ws:
        await ws.send(json.dumps({"type": "pin_hello", "payload": {"pin": pin, "deviceName": "Máy thử"}}))
        return json.loads(await asyncio.wait_for(ws.recv(), 5))


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_pin_gives_the_full_pairing_once(run):  # noqa: F811
    async def scenario(bridge):
        assert (await ask(bridge, "123456"))["type"] == "auth_error"  # PC chưa hiện mã nào
        code = bridge.new_pin()["code"]
        assert len(code) == 6
        assert bridge.status()["pin"]["code"] == code
        assert "mã hóa" in (await ask(bridge, code, tls=False))["payload"]["message"]
        assert "Sai mã PIN" in (await ask(bridge, wrong(code)))["payload"]["message"]
        ok = await ask(bridge, f"{code[:3]}-{code[3:]}")
        assert ok["type"] == "pin_ok"
        assert ok["payload"] == bridge.pairing()["qr"]
        assert bridge.status()["pin"] is None
        assert (await ask(bridge, code))["type"] == "auth_error"
    run(scenario)


def test_pin_cannot_be_guessed_or_used_late(run, monkeypatch):  # noqa: F811
    async def scenario(bridge):
        code = bridge.new_pin()["code"]
        for _ in range(mobile_bridge.PIN_MAX_TRIES):
            assert (await ask(bridge, wrong(code)))["type"] == "auth_error"
        assert (await ask(bridge, code))["type"] == "auth_error"
        monkeypatch.setattr(mobile_bridge, "PIN_TTL_SEC", -1.0)
        assert (await ask(bridge, bridge.new_pin()["code"]))["type"] == "auth_error"
    run(scenario)
