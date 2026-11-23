import csv
import importlib.util
import json
import tempfile
import threading
import unittest
from collections import deque
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen


spec = importlib.util.spec_from_file_location("demo_server", Path(__file__).with_name("server.py"))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.results = Path(self.temp.name)
        self.run = self.results / "study" / "run-1"
        self.run.mkdir(parents=True)
        with (self.run / "summary.csv").open("w", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=["slice", "uplink_mbps", "downlink_mbps",
                                                      "idle_ping_avg_ms", "loaded_ping_avg_ms"])
            writer.writeheader()
            writer.writerows([
                {"slice": "000001", "uplink_mbps": "38", "downlink_mbps": "38", "idle_ping_avg_ms": "2", "loaded_ping_avg_ms": "50"},
                {"slice": "000002", "uplink_mbps": "9", "downlink_mbps": "9", "idle_ping_avg_ms": "2", "loaded_ping_avg_ms": "120"},
            ])
        self.patch_results = patch.object(server, "RESULTS", self.results)
        self.patch_results.start()

    def tearDown(self):
        self.patch_results.stop()
        self.temp.cleanup()

    def test_discovery_and_policy(self):
        self.assertEqual(server.runs()[0]["id"], "study/run-1")
        self.assertEqual(len(server.record("study/run-1", server.runs())["rows"]), 2)
        self.assertEqual(server.policy_data()["000001"]["five_qi"], 8)

    def test_single_run_distribution_uses_iperf_intervals_and_ping_packets(self):
        for slice_id in ("000001", "000002"):
            for direction in ("uplink", "downlink"):
                report = {"intervals": [
                    {"sum": {"bits_per_second": value * 1_000_000, "omitted": False}}
                    for value in (10, 20, 30)
                ]}
                (self.run / f"slice-{slice_id}-{direction}.json").write_text(json.dumps(report))
            for name in ("ping.txt", "loaded-ping.txt"):
                content = "\n".join(f"64 bytes: icmp_seq={i} time={i}.0 ms" for i in range(1, 5))
                (self.run / f"slice-{slice_id}-{name}").write_text(
                    content + "\n4 packets transmitted, 4 received, 0% packet loss\n")

        result = server.record("study/run-1", server.runs())
        self.assertEqual(result["distribution_scope"], "run")
        self.assertEqual(len(result["distribution"]), 8)
        by_metric = {row["metric"]: row for row in result["distribution"] if row["slice"] == "000001"}
        self.assertEqual(by_metric["uplink_mbps"]["samples"], 3)
        self.assertEqual(by_metric["uplink_mbps"]["mean"], "20.000")
        self.assertEqual(by_metric["uplink_mbps"]["p95"], "30.000")
        self.assertEqual(by_metric["loaded_rtt_ms"]["samples"], 4)
        self.assertEqual(by_metric["loaded_rtt_ms"]["median"], "2.500")

    def test_existing_experiment_distribution_stays_aggregated(self):
        with (self.run.parent / "distribution.csv").open("w", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=["slice", "metric", "samples", "mean"])
            writer.writeheader()
            writer.writerow({"slice": "000001", "metric": "uplink_mbps", "samples": "5", "mean": "38.000"})
        result = server.record("study/run-1", server.runs())
        self.assertEqual(result["distribution_scope"], "experiment")
        self.assertEqual(result["distribution_run_count"], 1)
        self.assertEqual(result["distribution"][0]["samples"], "5")

    def test_console_collects_all_docker_services_and_action_output(self):
        with patch.object(server, "CONSOLE_EVENTS", deque(maxlen=3)), \
             patch.object(server, "CONSOLE_SEEN", set()), \
             patch.object(server, "CONSOLE_SEEN_ORDER", deque()), \
             patch.object(server, "CONSOLE_SEQUENCE", 0):
            server.append_console("docker", "ue1  | 2026-11-23T10:00:00Z Registered", deduplicate=True)
            server.append_console("docker", "upf2 | 2026-11-23T10:00:01Z Session created", deduplicate=True)
            server.append_console("docker", "ue1        | 2026-11-23T10:00:00Z Registered", deduplicate=True)
            server.append_console("action", "measure: started")
            snapshot = server.console_snapshot()
            self.assertTrue(snapshot["generation"])
            self.assertEqual([event["source"] for event in snapshot["events"]],
                             ["docker", "docker", "action"])
            self.assertIn("ue1", snapshot["events"][0]["text"])
            self.assertIn("upf2", snapshot["events"][1]["text"])
            self.assertEqual(len(server.console_snapshot(2)["events"]), 1)

    def test_artifact_rejects_path_traversal(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{httpd.server_port}"
        try:
            with urlopen(base + "/api/artifact?run=study%2Frun-1&file=summary.csv") as response:
                self.assertIn("000001", response.read().decode())
            with self.assertRaises(HTTPError) as error:
                urlopen(base + "/api/artifact?run=study%2Frun-1&file=..%2F..%2Fserver.py")
            self.assertEqual(error.exception.code, 404)
            error.exception.close()
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
