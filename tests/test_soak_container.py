"""FR-04/11/13: never promote an incomplete soak or reuse a deployment's volumes."""

import io
import os
import unittest
from unittest.mock import patch

from scripts import soak_container


def series():
    samples = []
    for index in range(3):
        samples.append(
            {
                "round": index,
                "time": 1000 + index * 30,
                "elapsed": index * 30,
                "readings": [
                    ["write", 20, None],
                    ["write", 30, None],
                    ["sessions/recent", 15, 1],
                    ["memories/list", 18, index],
                ],
                "queue": {"completed": index * 2, "pending": 2},
                "receipts": (index + 1) * 2,
                "errors": {},
                "sqlite_read_ms": 0.3,
            }
        )
    samples.append(
        {
            "final": True,
            "elapsed": 63,
            "receipts": 6,
            "model": {"extract": 6},
            "queue": {"completed": 6},
            "busy": {"read_lock_retries": 2},
            "errors": {},
            "sqlite_read_ms": 1,
        }
    )
    return samples


class SoakTests(unittest.TestCase):
    def test_short_run_is_distinct_from_a_full_day(self):
        report = soak_container.summarize(series(), seconds=60, interval=30)
        self.assertTrue(report["passed"])
        self.assertEqual(report["peak_unfinished"], 2)
        self.assertEqual(report["probe_read_retries"], 2)
        self.assertEqual(report["latency_ms"]["write"], {"count": 6, "p95": 30, "max": 30})
        full = soak_container.summarize(series(), seconds=86400, interval=30)
        self.assertEqual(full["failures"], ["insufficient_duration"])

    def test_partial_or_concatenated_runs_are_rejected(self):
        for samples in ([], series()[:-1], series() + series()):
            with self.subTest(length=len(samples)), self.assertRaises(ValueError):
                soak_container.summarize(samples, seconds=60, interval=30)

    def test_failure_or_missing_evidence_at_any_stage_cannot_pass(self):
        for index, fields, failure in (
            (1, {"time": 1400}, "sample_gap"),
            (1, {"round": 4}, "sample_gap"),
            (1, {"readings": []}, "missing_operation"),
            (1, {"errors": {"read": 1}}, "request_error"),
            (-1, {"receipts": 5}, "unexpected_receipts_or_backlog"),
            (-1, {"queue": {"completed": 5, "failed": 1}}, "unexpected_receipts_or_backlog"),
            (-1, {"model": {"probe": 6}}, "missing_extraction"),
        ):
            with self.subTest(fields=fields):
                samples = series()
                samples[index].update(fields)
                result = soak_container.summarize(samples, seconds=60, interval=30)
                self.assertFalse(result["passed"])
                self.assertIn(failure, result["failures"])
        samples = series()
        for sample in samples[:-1]:
            sample["readings"][-1][2] = 0
        self.assertIn(
            "no_readback", soak_container.summarize(samples, seconds=60, interval=30)["failures"]
        )

    def test_docker_inherits_no_installer_volumes_or_compose_overrides(self):
        overrides = {"CMH_DATA_VOLUME": "existing", "COMPOSE_FILE": "existing.yaml"}
        with (
            patch.dict(os.environ, overrides),
            patch.object(soak_container.subprocess, "check_output", return_value=""),
            patch.object(soak_container.subprocess, "run") as command,
        ):
            soak_container.run("local:test", 60, 30, io.StringIO())
        for entry in command.call_args_list:
            self.assertFalse(overrides.keys() & entry.kwargs["env"].keys())
            self.assertTrue(entry.args[0][3].startswith("cmh-soak-"))
        self.assertEqual(command.call_args.args[0][-2:], ["down", "--volumes"])
