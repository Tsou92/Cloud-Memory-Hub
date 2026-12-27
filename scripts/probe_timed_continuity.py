"""FR-04/FR-05: time a peer's visible messages reaching an existing Claude session.

Use --local-fixture or the private two-host JSON accepted by probe_two_hosts.py.
For two hosts, specify absolute paths to the remote probe_timed_peer.py and
Claude CLI. The peer script needs probe_claude_native.py next to it. Both
Pythons must have the product installed. Use an empty, disposable project:
the probe adds synthetic records. SSH carries only test control messages.
"""

import argparse
import json
import os
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from probe_agent_access import device_config
from probe_automatic_session_handoff import model_context
from probe_claude_native import ModelStub
from probe_claude_recall import LiveHub
from probe_claude_visible_hook import agent_call
from probe_timed_peer import serving, session
from probe_two_hosts import configuration, launch_environment, preflight, same_project


def sender_command(peer, script, claude):
    if not Path(script).is_absolute() or not Path(claude).is_absolute():
        raise ValueError("absolute_sender_paths_required")
    args = [
        peer["python"],
        str(script),
        "--python",
        peer["python"],
        "--config",
        peer["agent_config"],
        "--claude",
        str(claude),
    ]
    if "ssh" not in peer:
        return args
    ssh, *options = peer["ssh"]
    return [
        ssh,
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ClearAllForwardings=yes",
        *options,
        shlex.join(args),
    ]


class Sender:
    def __init__(self, process):
        self.process = process

    def expect(self, target):
        stream = self.process.stdout
        if not select.select([stream], [], [], 45)[0] or stream.readline().strip() != target:
            raise RuntimeError("no_sender_" + target)

    def send(self, text, target):
        start = time.monotonic()
        print(text, file=self.process.stdin, flush=True)
        self.expect(target)
        return start

    def ask(self, text, answer):
        return self.send(json.dumps([text, answer]), "question")

    def release(self):
        # Start before the synthetic answer is released. This includes the
        # sender's Stop hook and avoids subtracting unrelated host clocks.
        return self.send("release", "complete")


@contextmanager
def connected(command):
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=launch_environment()
    ) as process:
        try:
            sender = Sender(process)
            sender.expect("ready")
            yield sender
            process.stdin.close()
            if process.wait(timeout=15):
                raise RuntimeError("sender_exit_failed")
        finally:
            if process.poll() is None:
                process.kill()


def measure(receiver, model, sender):
    original = receiver.turn("开始校验测试项目。")["session_id"]
    timings = {}

    def receive(name, start, prompt, required, forbidden=()):
        count = len(model.requests)
        result = receiver.turn(prompt)
        elapsed = time.monotonic() - start
        assert result["session_id"] == original, "receiver_reopened"
        assert len(model.requests) == count + 1, "unexpected_request_count"
        context = model_context(model.requests[-1], required[0])
        rows = [json.loads(line) for line in context.splitlines() if line.startswith('{"scope_id"')]
        summaries = [row["content"] for row in rows if row["kind"] == "session_summary"]
        assert summaries and all(text in summaries[0] for text in required), "wrong_summary"
        assert not any(text in "\n".join(summaries) for text in forbidden), "unrelated_progress"
        timings[name] = round(elapsed * 1000, 2)
        if elapsed > 60:
            raise TimeoutError(f"{name}_exceeded_60_seconds_{timings[name]}ms")
        return summaries

    sender.ask("设计一组星砂图标。", "星砂图标已改用青色描边。")
    receive("plain", sender.release(), "继续", ["星砂图标", "青色描边"])
    sender.ask("继续改进备份任务。", "备份任务使用双份副本。")
    target = sender.release()
    sender.ask("安排天气预报。", "天气预报改为每周更新。")
    sender.release()
    receive("topic", target, "继续备份", ["备份任务", "双份副本"], ["每周更新"])
    pending = sender.ask("蜂鸟归档的间隔应该多久？", "蜂鸟归档采用三十分钟间隔。")
    receive("pending", pending, "继续", ["蜂鸟归档", "未见本轮回复"], ["三十分钟", "每周更新"])
    receive("late", sender.release(), "继续", ["蜂鸟归档", "三十分钟"], ["未见本轮回复"])
    sender.ask("决定: 图片裁剪=保留原比例", "已记下原比例。")
    sender.release()
    sender.ask("决定: 图片裁剪=改用方形", "已记下方形。")
    conflict = receive("conflict", sender.release(), "项目状态", ["待确认", "图片裁剪"])
    for value in ("保留原比例", "改用方形"):
        assert any(value in row and "待确认" in row for row in conflict), "choice_not_flagged"
    assert sum("待确认" in row for row in conflict) == 2, "missing_alternative"
    return timings


def exercise(local, remote, script, claude):
    executable = shutil.which("claude")
    if not executable or not __debug__:
        raise RuntimeError("claude_and_assertions_required")
    endpoints = local, remote
    states = [agent_call(endpoint, "status") for endpoint in endpoints]
    same_project(*states)
    for endpoint, state in zip(endpoints, states, strict=True):
        assert not state["queued"] and not state["rejected"], "empty_outbox_required"
        history = agent_call(endpoint, "recent", {"limit": 1})
        assert not history.get("served_from_cache"), "online_preflight_required"
        assert not history["items"], "empty_project_required"
    command = sender_command(remote, script, claude)
    with (
        serving(ModelStub("synthetic-" + uuid4().hex)) as model,
        session(executable, model, local["python"], local["agent_config"]) as reader,
        connected(command) as sender,
    ):
        timings = measure(reader, model, sender)
    return {"status": "passed", "model": "synthetic", "upper_bound_ms": timings}


def fixture():
    with tempfile.TemporaryDirectory(prefix="cmh-timed-") as private:
        root = Path(private).resolve()
        with closing(LiveHub(root)) as hub:
            scope = hub.call(
                "/hub/v1/projects",
                method="POST",
                status=201,
                body={"display_name": "Synthetic continuity"},
            )["project_id"]
            local, remote = (
                {
                    "python": sys.executable,
                    "agent_config": str(device_config(hub, root / s, scope, s)),
                }
                for s in ("first", "second")
            )
            script = Path(__file__).resolve().with_name("probe_timed_peer.py")
            return exercise(local, remote, script, shutil.which("claude"))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--local-fixture", action="store_true")
    source.add_argument("--config-file", type=Path)
    parser.add_argument("--peer-script", type=Path)
    parser.add_argument("--peer-claude", type=Path)
    args = parser.parse_args()
    if args.local_fixture:
        result = fixture()
    else:
        if not args.peer_script or not args.peer_claude:
            parser.error("paired mode requires --peer-script and --peer-claude")
        if not __debug__:
            parser.error("assertions required")
        config = configuration(args.config_file)
        local, remote = config["local"], config["remote"]
        same_project(*(preflight(endpoint, config["hub_origin"]) for endpoint in (local, remote)))
        result = exercise(local, remote, args.peer_script, args.peer_claude)
    print(json.dumps({**result, "transport": "local" if args.local_fixture else "ssh"}))


if __name__ == "__main__":
    main()
