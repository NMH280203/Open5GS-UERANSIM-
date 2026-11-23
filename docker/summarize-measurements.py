#!/usr/bin/env python3
"""Summarize repeated two-slice measurements without external packages."""

import argparse
import csv
import math
import re
import statistics
from pathlib import Path


METRICS = (
    "uplink_mbps",
    "downlink_mbps",
    "idle_rtt_ms",
    "loaded_rtt_ms",
)
PING_TIME = re.compile(r"\btime=([0-9.]+)\s+ms")
PING_COUNTS = re.compile(r"(\d+) packets transmitted, (\d+) received")


def ping_data(path: Path) -> tuple[list[float], int, int]:
    content = path.read_text()
    samples = [float(value) for value in PING_TIME.findall(content)]
    counts = PING_COUNTS.search(content)
    if not counts or len(samples) != int(counts.group(2)):
        raise ValueError(f"Invalid or incomplete ping output: {path}")
    return samples, int(counts.group(1)), int(counts.group(2))


def summarize(values: list[float]) -> dict[str, str | int]:
    ordered = sorted(values)
    return {
        "samples": len(values),
        "min": f"{ordered[0]:.3f}",
        "median": f"{statistics.median(values):.3f}",
        "mean": f"{statistics.mean(values):.3f}",
        "p95": f"{ordered[math.ceil(0.95 * len(ordered)) - 1]:.3f}",
        "max": f"{ordered[-1]:.3f}",
        "stdev": f"{statistics.stdev(values):.3f}" if len(values) > 1 else "0.000",
    }


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    args = parser.parse_args()
    runs = sorted(args.experiment.glob("run-*/summary.csv"))
    if not runs:
        parser.error("No run-*/summary.csv files found")

    measurements: dict[tuple[str, str], list[float]] = {}
    loss: dict[tuple[str, str], list[int]] = {}
    run_rows = []
    for summary in runs:
        with summary.open(newline="") as source:
            rows = list(csv.DictReader(source))
        if {row["slice"] for row in rows} != {"000001", "000002"} or len(rows) != 2:
            raise ValueError(f"Expected one row for each slice: {summary}")

        for row in rows:
            slice_id = row["slice"]
            run_rows.append({"run": summary.parent.name, **row})
            for metric in ("uplink_mbps", "downlink_mbps"):
                measurements.setdefault((slice_id, metric), []).append(float(row[metric]))

            for phase, filename in (
                ("idle", f"slice-{slice_id}-ping.txt"),
                ("loaded", f"slice-{slice_id}-loaded-ping.txt"),
            ):
                samples, sent, received = ping_data(summary.parent / filename)
                measurements.setdefault((slice_id, f"{phase}_rtt_ms"), []).extend(samples)
                totals = loss.setdefault((slice_id, phase), [0, 0])
                totals[0] += sent
                totals[1] += received

    write_csv(args.experiment / "runs.csv", list(run_rows[0]), run_rows)
    distribution_rows = [
        {"slice": slice_id, "metric": metric, **summarize(measurements[(slice_id, metric)])}
        for slice_id in ("000001", "000002")
        for metric in METRICS
    ]
    write_csv(args.experiment / "distribution.csv", list(distribution_rows[0]), distribution_rows)
    loss_rows = [
        {
            "slice": slice_id,
            "phase": phase,
            "sent": loss[(slice_id, phase)][0],
            "received": loss[(slice_id, phase)][1],
            "loss_percent": f"{100 * (1 - loss[(slice_id, phase)][1] / loss[(slice_id, phase)][0]):.3f}",
        }
        for slice_id in ("000001", "000002")
        for phase in ("idle", "loaded")
    ]
    write_csv(args.experiment / "loss.csv", list(loss_rows[0]), loss_rows)
    print(f"Summarized {len(runs)} runs in {args.experiment}")


if __name__ == "__main__":
    main()
