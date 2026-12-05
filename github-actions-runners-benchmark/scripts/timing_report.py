#!/usr/bin/env python3
"""Turn a GitHub Actions run's job list into a side-by-side timing table.

Usage:
    gh api "repos/OWNER/REPO/actions/runs/RUN_ID/attempts/N/jobs?per_page=100" > jobs.json
    python3 timing_report.py jobs.json --baseline ubuntu-latest \
        --candidate avrea-ubuntu-latest-4-vcpu --title "cache: off"

Jobs must be named "<job> (<runner label>)", which is how the benchmark
workflow names its matrix jobs. Output is GitHub-flavoured markdown, ready
for $GITHUB_STEP_SUMMARY or a blog post.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

JOB_NAME = re.compile(r"^(?P<job>.+) \((?P<runner>[^()]+)\)$")


def ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seconds(start: str | None, end: str | None) -> float | None:
    a, b = ts(start), ts(end)
    if a is None or b is None:
        return None
    return max((b - a).total_seconds(), 0.0)


def fmt(secs: float | None) -> str:
    if secs is None:
        return "-"
    secs = round(secs)
    minutes, rest = divmod(secs, 60)
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"


def speedup(base: float | None, cand: float | None) -> str:
    if not base or not cand:
        return "-"
    return f"{base / cand:.1f}x"


def collect(jobs: list[dict]) -> dict:
    """Return {runner: {job: {"duration", "queue", "start", "end", "steps"}}}."""
    out: dict[str, dict[str, dict]] = {}
    for j in jobs:
        m = JOB_NAME.match(j.get("name", ""))
        if not m or j.get("conclusion") == "skipped":
            continue
        steps = {}
        for s in j.get("steps") or []:
            d = seconds(s.get("started_at"), s.get("completed_at"))
            if d is not None:
                steps[s["name"]] = d
        out.setdefault(m["runner"], {})[m["job"]] = {
            "duration": seconds(j.get("started_at"), j.get("completed_at")),
            "queue": seconds(j.get("created_at"), j.get("started_at")),
            "start": ts(j.get("started_at")),
            "end": ts(j.get("completed_at")),
            "conclusion": j.get("conclusion"),
            "steps": steps,
        }
    return out


def wall_clock(jobs: dict[str, dict]) -> float | None:
    starts = [j["start"] for j in jobs.values() if j["start"]]
    ends = [j["end"] for j in jobs.values() if j["end"]]
    if not starts or not ends:
        return None
    return (max(ends) - min(starts)).total_seconds()


def render(data: dict, baseline: str, candidate: str, title: str, min_step: float) -> str:
    base, cand = data.get(baseline, {}), data.get(candidate, {})
    job_names = sorted(set(base) | set(cand))
    lines = [
        f"## Runner benchmark ({title})",
        "",
        f"| Job | `{baseline}` | `{candidate}` | Speedup |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name in job_names:
        b = base.get(name, {}).get("duration")
        c = cand.get(name, {}).get("duration")
        flag = ""
        if base.get(name, {}).get("conclusion") not in (None, "success") or cand.get(name, {}).get(
            "conclusion"
        ) not in (None, "success"):
            flag = " (failed)"
        lines.append(f"| {name}{flag} | {fmt(b)} | {fmt(c)} | {speedup(b, c)} |")
    b_wall, c_wall = wall_clock(base), wall_clock(cand)
    lines.append(f"| **Wall clock, all jobs** | **{fmt(b_wall)}** | **{fmt(c_wall)}** | **{speedup(b_wall, c_wall)}** |")

    b_q = max((j["queue"] or 0 for j in base.values()), default=None)
    c_q = max((j["queue"] or 0 for j in cand.values()), default=None)
    lines += ["", f"Longest queue wait: `{baseline}` {fmt(b_q)}, `{candidate}` {fmt(c_q)} (not included above).", ""]

    lines += [
        "### Step timings",
        "",
        f"| Job | Step | `{baseline}` | `{candidate}` | Speedup |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for name in job_names:
        b_steps = base.get(name, {}).get("steps", {})
        c_steps = cand.get(name, {}).get("steps", {})
        ordered = list(b_steps) + [s for s in c_steps if s not in b_steps]
        for step in ordered:
            b, c = b_steps.get(step), c_steps.get(step)
            if max(b or 0, c or 0) < min_step:
                continue
            lines.append(f"| {name} | {step} | {fmt(b)} | {fmt(c)} | {speedup(b, c)} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("jobs_json")
    p.add_argument("--baseline", required=True, help="runner label to compare against, e.g. ubuntu-latest")
    p.add_argument("--candidate", required=True, help="runner label being tested")
    p.add_argument("--title", default="")
    p.add_argument("--min-step", type=float, default=2.0, help="hide steps faster than this (seconds)")
    args = p.parse_args()

    with open(args.jobs_json) as f:
        payload = json.load(f)
    jobs = payload["jobs"] if isinstance(payload, dict) else payload
    print(render(collect(jobs), args.baseline, args.candidate, args.title, args.min_step))
    return 0


if __name__ == "__main__":
    sys.exit(main())
