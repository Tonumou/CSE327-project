# Unit tests for the EV charging turnover rules (ev_charging.py, Feature 4).
import datetime

import pytest

import ev_charging as ev

END = datetime.datetime(2026, 12, 18, 14, 0)


def at(minutes):
    """A time 'minutes' after the charging time ends (negative = before)."""
    return END + datetime.timedelta(minutes=minutes)


@pytest.mark.parametrize("minutes, stage", [
    (-30, ev.CHARGING),
    (-ev.SOON_MINUTES - 1, ev.CHARGING),
    (-ev.SOON_MINUTES, ev.ENDING_SOON),
    (-1, ev.ENDING_SOON),
    (0, ev.CHARGED),
    (ev.IDLE_GRACE_MINUTES - 1, ev.CHARGED),
    (ev.IDLE_GRACE_MINUTES, ev.IDLE),
    (120, ev.IDLE),
])
def test_turnover_stage(minutes, stage):
    assert ev.turnover_stage(END, at(minutes)) == stage


def test_no_idle_minutes_inside_the_grace_time():
    assert ev.idle_minutes(END, at(-5)) == 0
    assert ev.idle_minutes(END, at(ev.IDLE_GRACE_MINUTES)) == 0


def test_idle_minutes_count_every_started_minute():
    assert ev.idle_minutes(END, at(ev.IDLE_GRACE_MINUTES + 0.1)) == 1
    assert ev.idle_minutes(END, at(ev.IDLE_GRACE_MINUTES + 4)) == 4


def test_idle_fee_per_minute_and_cap():
    assert ev.idle_fee(END, at(ev.IDLE_GRACE_MINUTES + 4)) == pytest.approx(4 * ev.IDLE_FEE_PER_MINUTE)
    assert ev.idle_fee(END, at(10_000)) == ev.IDLE_FEE_CAP


def test_rules_match_the_constants():
    r = ev.rules()
    assert r["rate_per_hour"] == ev.EV_RATE_PER_HOUR == 5.00
    assert r["idle_fee_cap"] == ev.IDLE_FEE_CAP
