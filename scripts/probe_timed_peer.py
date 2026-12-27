"""Sender for probe_timed_continuity.py. Only use a disposable test project."""

import argparse
import json
import os
import shlex
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

from probe_claude_native import ModelStub, NativeSession


class PausedModel(ModelStub):
    """Let the receiver inspect the question before the sender can answer."""

    def __init__(self):
        super().__init__("synthetic-" + uuid4().hex)
        self.question = threading.Event()
        self.release = threading.Event()
        self.text = None

    def reply(self, number):
        self.question.set()
        if not self.release.wait(30):
            raise TimeoutError("synthetic_reply_not_released")
        return self.text


@contextmanager
def serving(model):
    thread = threading.Thread(target=model.serve_forever, daemon=True)
    thread.start()
    try:
        yield model
    finally:
        model.shutdown()
        model.server_close()
        thread.join(5)


@contextmanager
def session(claude, model, python, config):
    with tempfile.TemporaryDirectory(prefix="cmh-synthetic-turn-") as private:
        root = Path(private).resolve()
        project = root / "project"
        project.mkdir()
        (root / "config").mkdir()
        command = shlex.join(
            [
                str(python),
                "-m",
                "cloud_memory_hub.agent_cli",
                "--config-file",
                str(config),
                "claude-hook",
                "--workspace",
                str(project),
            ]
        )
        hooks = {
            name: [{"hooks": [{"type": "command", "command": command, "timeout": 20}]}]
            for name in ("UserPromptSubmit", "Stop")
        }
        (root / "settings.json").write_text(json.dumps({"hooks": hooks}))
        with closing(NativeSession(root, str(claude), model)) as cli:
            yield cli
            cli.finish()


def serve(claude, python, config):
    os.umask(0o077)
    with serving(PausedModel()) as model, ThreadPoolExecutor(max_workers=1) as pool:
        print("ready", flush=True)
        for line in sys.stdin:
            prompt, model.text = json.loads(line)
            model.question.clear()
            model.release.clear()
            with session(claude, model, python, config) as cli:
                future = pool.submit(cli.turn, prompt)
                try:
                    if not model.question.wait(25):
                        raise TimeoutError("no_sender_request")
                    print("question", flush=True)
                    if sys.stdin.readline().strip() != "release":
                        raise RuntimeError("sender_cancelled")
                finally:
                    model.release.set()
                if future.result(timeout=25).get("result") != model.text:
                    raise RuntimeError("sender_answer_mismatch")
                print("complete", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claude", required=True)
    parser.add_argument("--python", required=True)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    serve(args.claude, args.python, args.config)
