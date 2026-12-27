"""Keep negative evidence out of the FR-04 / FR-11 manual acceptance report."""

import json
import shlex
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def timing(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import probe_timed_continuity

    return probe_timed_continuity


def test_remote_command_is_quoted_and_disallows_forwarding(timing):
    peer = {"ssh": ["ssh", "test-peer"], "python": "/a b/python", "agent_config": "/a'b/c"}
    command = timing.sender_command(peer, "/probe tools/peer.py", "/apps/claude")
    assert "ClearAllForwardings=yes" in command and "BatchMode=yes" in command
    assert shlex.split(command[-1]) == [
        peer["python"],
        "/probe tools/peer.py",
        "--python",
        peer["python"],
        "--config",
        peer["agent_config"],
        "--claude",
        "/apps/claude",
    ]


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"queued": 1}, "empty_outbox_required"),
        ({"rejected": {"denied": 1}}, "empty_outbox_required"),
        ({"items": [{}]}, "empty_project_required"),
        ({"served_from_cache": True}, "online_preflight_required"),
        ({"device_id": "first"}, "independent_devices_required"),
    ],
)
def test_no_sender_on_unsafe_preflight(timing, monkeypatch, extra, reason):
    def command(name, *args):
        return {
            "instance_id": "hub",
            "device_id": name,
            "scope_id": "scope",
            "source_id": name,
            "items": [],
            "queued": 0,
            "rejected": {},
            **(extra if name == "peer" else {}),
        }

    monkeypatch.setattr(timing.shutil, "which", lambda _: "/apps/claude")
    monkeypatch.setattr(timing, "agent_call", command)
    monkeypatch.setattr(timing, "connected", lambda *_: pytest.fail("started sender"))
    with pytest.raises(AssertionError, match=reason):
        timing.exercise("first", "peer", "/probe.py", "/apps/claude")


@pytest.mark.parametrize("failure", ["reopened", "expired", "stale"])
def test_rejects_a_reopened_session_late_context_or_unrelated_answer(timing, failure):
    model = SimpleNamespace(requests=[])

    def turn(prompt):
        if prompt != "继续":
            return {"session_id": "original"}
        row = {"scope_id": "scope", "kind": "session_summary", "content": "星砂图标"}
        if failure != "stale":
            row["content"] += "青色描边"
        text = "<cmh_memory_context>\n" + json.dumps(row, ensure_ascii=False)
        part = {"text": text + "\n</cmh_memory_context>"}
        model.requests.append({"messages": [{"content": [part]}]})
        return {"session_id": "new" if failure == "reopened" else "original"}

    sender = SimpleNamespace(
        ask=lambda *_: None,
        release=lambda: timing.time.monotonic() - (61 if failure == "expired" else 0),
    )
    expected = {
        "reopened": (AssertionError, "receiver_reopened"),
        "expired": (TimeoutError, "exceeded_60_seconds"),
        "stale": (AssertionError, "wrong_summary"),
    }
    error, reason = expected[failure]
    with pytest.raises(error, match=reason):
        timing.measure(SimpleNamespace(turn=turn), model, sender)


def test_wrong_release_digest_stops_before_installation(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "scripts"))
    import probe_client_reinstall as reinstall

    (tmp_path / "manifest.json").write_text("{}")
    monkeypatch.setattr(reinstall, "install", lambda *_: pytest.fail("ran installer"))
    with pytest.raises(ValueError, match="client_manifest_digest_mismatch"):
        reinstall.probe(tmp_path, "0" * 64)
