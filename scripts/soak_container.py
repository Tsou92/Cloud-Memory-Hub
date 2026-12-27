"""Run the synthetic write/read/extraction soak in a new, isolated Compose project."""

import argparse
import json
import math
import os
import shutil
import subprocess
import tempfile
import uuid
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPERATIONS = Counter({"write": 2, "sessions/recent": 1, "memories/list": 1})


def summarize(samples, *, seconds, interval):
    """Require an uninterrupted timeline, actual reads, and a fully drained queue."""
    timings = defaultdict(list)
    nonempty = set()
    peak = 0
    previous = None
    rounds = 0
    final = None
    failures = set()
    for sample in samples:
        if final is not None:
            raise ValueError("Data after final sample")
        if sample["errors"]:
            failures.add("request_error")
        queue = sample["queue"]
        peak = max(peak, sum(queue.values()) - queue.get("completed", 0))
        timings["sqlite_read"].append(sample["sqlite_read_ms"])
        if sample.get("final"):
            final = sample
            continue
        if sample["round"] != rounds or (previous is None and sample["elapsed"] > 1):
            failures.add("sample_gap")
        if previous is not None:
            for key in ("elapsed", "time"):
                gap = sample[key] - previous[key]
                if gap < 0 or gap > interval * 2 + 1:
                    failures.add("sample_gap")
        readings = sample["readings"]
        if Counter(entry[0] for entry in readings) != OPERATIONS:
            failures.add("missing_operation")
        for name, ms, size in readings:
            if ms is None:
                failures.add("request_error")
            else:
                timings[name].append(ms)
            if size:
                nonempty.add(name)
        previous = sample
        rounds += 1
    if not previous or final is None:
        raise ValueError("Incomplete soak, missing workload or final drain")
    if previous["elapsed"] < seconds or rounds < 1 + math.ceil(seconds / interval):
        failures.add("insufficient_duration")
    if not {"sessions/recent", "memories/list"} <= nonempty:
        failures.add("no_readback")
    if final["receipts"] != 2 * rounds or final["queue"] != {"completed": 2 * rounds}:
        failures.add("unexpected_receipts_or_backlog")
    if final["model"].get("extract", 0) < 2 * rounds:
        failures.add("missing_extraction")
    latency = {}
    for operation, values in timings.items():
        values.sort()
        latency[operation] = {
            "count": len(values),
            "p95": values[math.ceil(0.95 * len(values)) - 1],
            "max": values[-1],
        }
    return {
        "passed": not failures,
        "failures": sorted(failures),
        "workload_seconds": previous["elapsed"],
        "rounds": rounds,
        "receipts": final["receipts"],
        "peak_unfinished": peak,
        "queue": final["queue"],
        "model": final["model"],
        "errors": final["errors"],
        "probe_read_retries": final["busy"].get("read_lock_retries", 0),
        "latency_ms": latency,
    }


def run(image, seconds, interval, log):
    # Do not inherit an installer's explicit volume names, override file or project.
    group = "cmh-soak-" + uuid.uuid4().hex
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CMH_", "COMPOSE_"))}
    env.update(CMH_IMAGE=image, CMH_PORT="0")
    with tempfile.TemporaryDirectory(prefix=group) as directory:
        shutil.copyfile(ROOT / "compose.yaml", Path(directory) / "compose.yaml")

        def compose(*args, **kwargs):
            subprocess.run(
                ["docker", "compose", "--project-name", group, *args],
                cwd=directory,
                env=env,
                check=True,
                text=True,
                **kwargs,
            )

        # Refuse existing project resources even in the event of a name collision.
        names = subprocess.check_output(["docker", "volume", "ls", "-q"], env=env, text=True)
        if any(name.startswith(group + "_") for name in names.splitlines()):
            raise RuntimeError("Unexpected existing Compose volumes")
        try:
            compose("run", "--rm", "-T", "--pull", "never", "setup", stdout=subprocess.DEVNULL)
            compose("up", "-d", "--wait", "--no-build", "--pull", "never", "hub")
            compose(
                "exec",
                "-T",
                "-e",
                "CMH_DISPOSABLE_FIXTURE=soak",
                "hub",
                "/opt/cmh/venv/bin/python",
                "-",
                str(seconds),
                str(interval),
                input=(ROOT / "scripts/probe_container_soak.py").read_text(),
                stdout=log,
            )
        finally:
            compose("down", "--volumes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=86400)
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--image", help="Local image to test. Omit to verify an existing log.")
    args = parser.parse_args()
    if not 1 <= args.interval <= args.seconds <= 604800:
        parser.error("Expected 1 <= interval <= seconds <= 604800")
    if args.image:
        with args.log.open("x", encoding="utf-8") as log:
            run(args.image, args.seconds, args.interval, log)
    with args.log.open(encoding="utf-8") as log:
        samples = (json.loads(line) for line in log if line.strip() != "initialized")
        result = summarize(samples, seconds=args.seconds, interval=args.interval)
    print(json.dumps(result, sort_keys=True))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
