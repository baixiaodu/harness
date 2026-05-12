"""Tests for lib.concurrency — ralph-spawned claude process detection."""

from __future__ import annotations

from lib import concurrency


def _fake_pgrep(pids: list[int]):
    """Return a stub pgrep callable that ignores the pattern."""
    return lambda _pattern: list(pids)


def test_no_processes_no_abort():
    result = concurrency.detect(self_pid=999, pgrep_fn=_fake_pgrep([]), env={})
    assert result == {"count": 0, "pids": [], "threshold": 4, "abort": False}


def test_only_self_excluded():
    result = concurrency.detect(self_pid=12345, pgrep_fn=_fake_pgrep([12345]), env={})
    assert result["count"] == 0
    assert result["abort"] is False


def test_below_threshold_no_abort():
    result = concurrency.detect(self_pid=1, pgrep_fn=_fake_pgrep([100, 101, 102]), env={})
    assert result["count"] == 3
    assert result["abort"] is False


def test_at_threshold_aborts():
    result = concurrency.detect(
        self_pid=1, pgrep_fn=_fake_pgrep([100, 101, 102, 103]), env={}
    )
    assert result["count"] == 4
    assert result["abort"] is True
    assert result["pids"] == [100, 101, 102, 103]


def test_env_override_lowers_threshold():
    result = concurrency.detect(
        self_pid=1,
        pgrep_fn=_fake_pgrep([100, 101]),
        env={"RALPH_MAX_CONCURRENT_CLAUDE": "2"},
    )
    assert result["threshold"] == 2
    assert result["abort"] is True


def test_env_override_invalid_falls_back():
    result = concurrency.detect(
        self_pid=1,
        pgrep_fn=_fake_pgrep([100, 101, 102]),
        env={"RALPH_MAX_CONCURRENT_CLAUDE": "garbage"},
    )
    assert result["threshold"] == 4
    assert result["abort"] is False


def test_pgrep_failure_returns_empty(monkeypatch):
    def boom(*_args, **_kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(concurrency.subprocess, "run", boom)
    assert concurrency._pgrep("anything") == []
