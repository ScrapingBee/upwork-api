"""Report Upwork jobs that were not there on the previous run.

    python upwork_watch.py python web-scraping --match scrap,crawl --min-hourly 25
    python upwork_watch.py python --state python.json --details 3

Run it from cron. The state file remembers every job id already seen, together
with its renewal date, so a reposted job is reported as RENEWED and not as new.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from upwork_client import Job, UpworkError, job_detail, pay_label, skill_page


def load_state(path: str) -> dict[str, str | None]:
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save_state(path: str, state: dict[str, str | None]) -> None:
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1)
    os.replace(temp, path)


def wanted(job: Job, words: list[str], min_hourly: float, min_fixed: float) -> bool:
    """A job with no published rate passes, because the client may still pay it."""
    if words:
        haystack = " ".join([job.title, job.description, *job.skills]).lower()
        if not any(word in haystack for word in words):
            return False
    if job.kind == "hourly":
        return job.hourly_max is None or job.hourly_max >= min_hourly
    return job.fixed_budget is None or job.fixed_budget >= min_fixed


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Watch Upwork skill pages for new jobs")
    parser.add_argument("skills", nargs="+")
    parser.add_argument("--match", default="", help="comma separated words, any may match")
    parser.add_argument("--min-hourly", type=float, default=0)
    parser.add_argument("--min-fixed", type=float, default=0)
    parser.add_argument("--state", default="upwork_seen.json")
    parser.add_argument("--details", type=int, default=0, metavar="N",
                        help="open the first N hits for proposals and client country")
    args = parser.parse_args()

    words = [w.strip().lower() for w in args.match.split(",") if w.strip()]
    state = load_state(args.state)
    hits: list[tuple[str, Job]] = []
    spent = failures = 0
    for slug in args.skills:
        try:
            page = skill_page(slug)
        except UpworkError as err:
            print(f"error: {err}", file=sys.stderr)
            failures += 1
            continue
        spent += page.credits
        for job in page.jobs:
            if job.id not in state:
                status = "NEW"
            elif job.renewed and job.renewed != state[job.id]:
                status = "RENEWED"
            else:
                continue
            state[job.id] = job.renewed
            if wanted(job, words, args.min_hourly, args.min_fixed):
                hits.append((status, job))

    for index, (status, job) in enumerate(hits):
        print(f"{status:<8}{pay_label(job):<17}{job.title[:60]}")
        print(f"        {job.url}")
        if index < args.details:
            try:
                detail = job_detail(job.url)
            except UpworkError as err:
                print(f"        detail failed: {err}")
                continue
            spent += detail.credits
            print(f"        proposals {detail.activity.get('Proposals', '?')}, "
                  f"client in {detail.client_country or 'unknown'}")
    save_state(args.state, state)
    print(f"{len(hits)} hits, {len(state)} ids remembered, {spent} credits")
    return 1 if failures == len(args.skills) else 0


if __name__ == "__main__":
    sys.exit(main())
