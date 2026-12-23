"""Địa chỉ card mạng gửi cho điện thoại để đánh thức máy tính từ xa."""
from types import SimpleNamespace as Box

import psutil
import pytest

import mobile_bridge


@pytest.fixture
def cards(monkeypatch):
    def card(ip, mac):
        return [Box(family=2, address=ip), Box(family=psutil.AF_LINK, address=mac)]
    found = {"VPN": card("10.8.0.2", ""), "Wi-Fi": card("192.168.1.5", "3c-7c-3f-12-34-56"), "lo": card("127.0.0.1", "00:00:00:00:00:00")}
    monkeypatch.setattr(psutil, "net_if_addrs", lambda: found)
    return found


def test_card_of_the_home_network(cards):
    assert mobile_bridge.card_address(["192.168.1.5"]) == "3C:7C:3F:12:34:56"
    assert mobile_bridge.card_address(["10.8.0.2", "192.168.1.5"]) == "3C:7C:3F:12:34:56"


def test_unknown_card_is_empty(cards):
    assert mobile_bridge.card_address(["127.0.0.1"]) == ""
    assert mobile_bridge.card_address(["172.16.0.9"]) == ""
    assert mobile_bridge.card_address([]) == ""
