"""Tests for alerts.py: cooldown gating and local alert history."""
from unittest import mock

from azure_inspect import alerts


def test_alert_records_history_even_when_telegram_unconfigured(tmp_path, monkeypatch):
    monkeypatch.setattr(alerts, "_DB_PATH", tmp_path / "alerts.db")
    with mock.patch("azure_inspect.alerts.send", return_value=False):
        sent = alerts.alert("k1", "something happened")
    assert sent is False
    history = alerts.recent()
    assert len(history) == 1
    assert history[0]["key"] == "k1"
    assert history[0]["message"] == "something happened"


def test_alert_respects_cooldown(tmp_path, monkeypatch):
    monkeypatch.setattr(alerts, "_DB_PATH", tmp_path / "alerts.db")
    with mock.patch("azure_inspect.alerts.send", return_value=True) as m:
        assert alerts.alert("k2", "first") is True
        assert alerts.alert("k2", "second") is False  # within cooldown, no-op
    assert m.call_count == 1
    assert len(alerts.recent()) == 1
