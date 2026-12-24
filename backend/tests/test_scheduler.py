"""Lịch hằng ngày không mất lượt khi Agent bận, app mở trễ, hoặc vừa sang ngày mới."""
import asyncio
import datetime as dt

import pytest

import scheduler
from config_store import ConfigStore
from scheduler import AgentScheduler, daily_due

DAY = dt.datetime(2026, 12, 24)


def at(hhmm, day=DAY):
    hour, minute = hhmm.split(":")
    return day.replace(hour=int(hour), minute=int(minute))


def daily(time="08:00", armed=None, ran=None):
    return {"daily_time": time, "armed_at": (armed or DAY - dt.timedelta(days=3)).timestamp(), "last_run_at": ran.timestamp() if ran else 0}


@pytest.mark.parametrize("now,due", [("07:59", False), ("08:00", True), ("08:47", True), ("10:00", True), ("10:01", False)])
def test_runs_late_but_not_too_late(now, due):
    assert daily_due(daily(), at(now)) is due


def test_runs_once_a_day():
    assert not daily_due(daily(ran=at("08:00")), at("08:30"))
    assert daily_due(daily(ran=at("08:00", DAY - dt.timedelta(days=1))), at("08:30"))
    assert daily_due(daily(ran=at("07:50")), at("08:00"))  # bấm Chạy ngay trước giờ hẹn thì tới giờ vẫn chạy


def test_turning_on_after_the_hour_waits_for_tomorrow():
    assert not daily_due(daily(armed=at("08:30")), at("08:40"))
    assert daily_due(daily(armed=at("08:00") + dt.timedelta(seconds=20)), at("08:00") + dt.timedelta(seconds=25))


def test_busy_past_midnight():
    assert daily_due(daily("23:50"), at("00:20"))
    assert not daily_due(daily("23:50", ran=at("23:50", DAY - dt.timedelta(days=1))), at("00:20"))


def test_bad_time_is_ignored():
    assert not daily_due(daily("sáng"), at("08:00")) and not daily_due(daily("25:00"), at("08:00"))


def test_schedule_waits_for_the_agent_then_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    store = ConfigStore()
    now = dt.datetime.now()
    sch = store.save_schedule("Sáng", "việc", "daily", daily_time=f"{now:%H:%M}")
    store.save_schedule("Trống", " ", "daily", daily_time=f"{now:%H:%M}")
    ran, busy = [], [True]

    class Engine:
        def busy_reason(self, _sid):
            return "bận" if busy[0] else ""

        async def start_run(self, **kw):
            ran.append(kw["user_prompt"])

    async def main():
        real = asyncio.sleep
        monkeypatch.setattr(scheduler.asyncio, "sleep", lambda _s: real(0.005))
        timer = AgentScheduler(store, Engine(), lambda _e: real(0))
        timer.start()
        await real(0.1)
        assert not ran
        busy[0] = False
        await real(0.2)
        await timer.stop()
    asyncio.run(main())
    assert ran == ["việc"]
    assert store.update_schedule(sch["id"], {"daily_time": "00:01"})["armed_at"] >= sch["armed_at"]
