"""Read public Upwork job pages through the ScrapingBee HTML API.

    export SCRAPINGBEE_API_KEY=...
    python upwork_client.py skill python react-js --csv jobs.csv
    python upwork_client.py job "/freelance-jobs/apply/<slug>_~<id>/" --json job.json

Standard library only. Two page types are read, both open without an account:

    /freelance-jobs/<skill>/          a skill page, 5 credits
    /freelance-jobs/apply/<slug>/     one job post, 5 credits
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

API = "https://app.scrapingbee.com/api/v1/"
SITE = "https://www.upwork.com"
LEVELS = {1: "Entry", 2: "Intermediate", 3: "Expert"}
# robots.txt closes this one skill page while leaving its siblings open.
CLOSED_SKILLS = {"fiction-writing"}


class UpworkError(RuntimeError):
    """The page did not come back, or came back without job data."""


@dataclass
class Job:
    id: str
    title: str
    kind: str                       # "hourly" or "fixed"
    fixed_budget: float | None      # fixed price jobs only
    hourly_max: float | None        # hourly jobs, when the client set a rate
    currency: str
    level: str | None
    workload: str | None
    duration: str | None
    created: str
    renewed: str | None
    url: str
    skills: list[str] = field(default_factory=list)
    description: str = ""


@dataclass
class SkillPage:
    skill: str
    total_open: int | None
    jobs: list[Job]
    credits: int


@dataclass
class JobDetail:
    url: str
    title: str
    posted: str
    currency: str | None
    unit: str | None                # "HOUR" for hourly posts
    pay_min: float | None
    pay_max: float | None
    client_country: str | None
    client_since: str | None
    activity: dict[str, str]
    description: str
    credits: int


def fetch(url: str, retries: int = 4, **params) -> tuple[str, int]:
    """Return (html, credits). Failed calls answer 500 and are not billed."""
    key = os.environ.get("SCRAPINGBEE_API_KEY")
    if not key:
        raise UpworkError("set SCRAPINGBEE_API_KEY first")
    query = urllib.parse.urlencode({"url": url, "render_js": "true", **params})
    request = urllib.request.Request(
        f"{API}?{query}", headers={"Authorization": f"Bearer {key}"})
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=150) as resp:
                cost = int(resp.headers.get("spb-cost") or 0)
                return resp.read().decode("utf-8", "replace"), cost
        except urllib.error.HTTPError as err:
            if err.code not in (429, 500) or attempt == retries:
                raise UpworkError(f"HTTP {err.code} for {url}") from err
        except (urllib.error.URLError, TimeoutError) as err:
            if attempt == retries:
                raise UpworkError(f"network error for {url}: {err}") from err
        time.sleep(2 ** attempt)
    raise UpworkError(f"no response for {url}")


def nuxt_payload(page: str):
    """Rebuild the object graph stored in <script id="__NUXT_DATA__">.

    The script holds one flat JSON array. Every integer inside an object or a
    list is an index into that same array, and a list that starts with a string
    is a type wrapper such as ["ShallowReactive", 2].
    """
    match = re.search(
        r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not match:
        raise UpworkError("no __NUXT_DATA__ block, this is not a real skill page")
    flat = json.loads(match.group(1))
    cache: dict[int, object] = {}

    def revive(index):
        if not isinstance(index, int) or isinstance(index, bool):
            return index
        if index < 0:               # negative numbers stand for undefined, NaN...
            return None
        if index in cache:
            return cache[index]
        value = flat[index]
        if isinstance(value, dict):
            out: object = {}
            cache[index] = out
            out.update({k: revive(v) for k, v in value.items()})
        elif isinstance(value, list) and value and isinstance(value[0], str):
            out = revive(value[1]) if len(value) == 2 else None
            cache[index] = out
        elif isinstance(value, list):
            out = []
            cache[index] = out
            out.extend(revive(v) for v in value)
        else:
            out = cache[index] = value
        return out

    return revive(0)


def to_job(raw: dict) -> Job:
    fixed = raw.get("type") == 1
    amount = (raw.get("amount") or {}).get("amount")
    return Job(
        id=raw["ciphertext"],
        title=raw["title"],
        kind="fixed" if fixed else "hourly",
        # Hourly posts carry amount 0 here. That is "not applicable", not free.
        fixed_budget=amount if fixed else None,
        hourly_max=None if fixed else (raw.get("maxAmount") or {}).get("amount"),
        currency=(raw.get("amount") or {}).get("currencyCode") or "USD",
        level=LEVELS.get(raw.get("contractorTier")),
        workload=raw.get("engagement"),
        duration=raw.get("durationLabel"),
        created=raw["createdOn"],
        renewed=raw.get("renewedOn"),
        url=SITE + raw["url"],
        skills=[s["prefLabel"] for s in raw.get("ontologySkills") or []],
        description=raw.get("description") or "",
    )


def skill_page(skill: str) -> SkillPage:
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", skill):
        raise UpworkError(f"{skill!r} is not a skill slug")
    if skill in CLOSED_SKILLS:
        raise UpworkError(f"robots.txt disallows /freelance-jobs/{skill}/")
    page, credits = fetch(f"{SITE}/freelance-jobs/{skill}/")
    # The key next to the data is a build hash, so match on shape instead.
    for block in (nuxt_payload(page).get("data") or {}).values():
        if isinstance(block, dict) and "jobs" in block and "totalJobs" in block:
            return SkillPage(skill, block["totalJobs"],
                             [to_job(j) for j in block["jobs"] or []], credits)
    raise UpworkError(f"no job list on the {skill} page")


def text_of(fragment: str) -> str:
    plain = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", html.unescape(plain)).strip()


def activity_of(page: str) -> dict[str, str]:
    """Proposals, interviews and invites from <li class="ca-item">."""
    out = {}
    for item in re.findall(r'<li class="ca-item".*?</li>', page, re.S):
        title = re.search(r'<span class="title"[^>]*>(.*?)</span>', item, re.S)
        values = re.findall(
            r'<(?:span|div) class="value"[^>]*>(.*?)</(?:span|div)>', item, re.S)
        if title and values:
            out[text_of(title.group(1)).rstrip(":")] = text_of(values[-1])
    return out


def job_detail(url: str) -> JobDetail:
    path = urllib.parse.urlsplit(url).path
    if not path.startswith("/freelance-jobs/apply/"):
        raise UpworkError("only /freelance-jobs/apply/ pages are read")
    page, credits = fetch(SITE + path)
    posting = None
    for raw in re.findall(
            r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            posting = data
            break
    if not posting:
        raise UpworkError("no JobPosting on the page, the job may be closed")
    salary = posting.get("baseSalary") or {}
    value = salary.get("value") or {}
    if not isinstance(value, dict):
        value = {"value": value}
    country = re.search(
        r'data-qa="client-location"[^>]*>\s*<strong[^>]*>(.*?)</strong>', page, re.S)
    since = re.search(
        r'data-qa="client-contract-date"[^>]*>(.*?)</div>', page, re.S)
    single = value.get("value")
    return JobDetail(
        url=SITE + path,
        title=html.unescape(posting["title"]),
        posted=posting["datePosted"],
        currency=salary.get("currency"),
        unit=value.get("unitText"),
        pay_min=value.get("minValue", single),
        pay_max=value.get("maxValue", single),
        client_country=text_of(country.group(1)) if country else None,
        client_since=text_of(since.group(1)).replace("Member since ", "")
        if since else None,
        activity=activity_of(page),
        description=text_of(posting.get("description") or ""),
        credits=credits,
    )


def write_csv(path: str, jobs: list[Job]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(Job.__dataclass_fields__))
        writer.writeheader()
        for job in jobs:
            writer.writerow({**asdict(job), "skills": "|".join(job.skills)})


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)


def pay_label(job: Job) -> str:
    if job.kind == "fixed":
        return f"${job.fixed_budget:g} fixed" if job.fixed_budget else "fixed"
    return f"up to ${job.hourly_max:g}/h" if job.hourly_max else "hourly, no rate"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Public Upwork job pages to JSON or CSV")
    sub = parser.add_subparsers(dest="command", required=True)
    skill = sub.add_parser("skill", help="read one or more skill pages")
    skill.add_argument("skills", nargs="+", help="slugs such as python or react-js")
    skill.add_argument("--csv")
    skill.add_argument("--json")
    job = sub.add_parser("job", help="read one job post")
    job.add_argument("url")
    job.add_argument("--json")
    args = parser.parse_args()

    try:
        if args.command == "job":
            detail = job_detail(args.url)
            shown = asdict(detail)
            if args.json:
                write_json(args.json, shown)
            shown["description"] = shown["description"][:120] + "..."
            print(json.dumps(shown, indent=2, ensure_ascii=False))
            return 0
        jobs: dict[str, Job] = {}
        spent = 0
        for slug in args.skills:
            page = skill_page(slug)
            fresh = [j for j in page.jobs if j.id not in jobs]
            jobs.update((j.id, j) for j in fresh)
            spent += page.credits
            print(f"{slug}: {len(page.jobs)} jobs read, {len(fresh)} new, "
                  f"{page.total_open} open in total")
    except UpworkError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    rows = sorted(jobs.values(), key=lambda j: j.created, reverse=True)
    for row in rows[:8]:
        print(f"  {row.created[:16]}  {pay_label(row):<16} {row.level or '-':<13} {row.title[:52]}")
    if args.csv:
        write_csv(args.csv, rows)
    if args.json:
        write_json(args.json, [asdict(r) for r in rows])
    print(f"{len(rows)} unique jobs, {spent} credits")
    return 0


if __name__ == "__main__":
    sys.exit(main())
