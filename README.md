# Upwork API

<p align="center">
  <a href="https://www.scrapingbee.com/">
    <img src="assets/upwork-api-banner.webp" alt="upwork-api" />
  </a>
</p>

[![checks](https://github.com/ScrapingBee/upwork-api/workflows/checks/badge.svg)](https://github.com/ScrapingBee/upwork-api/actions)
[![license](https://img.shields.io/github/license/ScrapingBee/upwork-api.svg)](LICENSE)

This [Upwork scraper](https://www.scrapingbee.com/scrapers/upwork-api/) turns public Upwork job pages into typed records with budget, hourly rate, skills, experience level and the full description. It runs on Python or Node through the ScrapingBee API, and each page costs 5 credits.

Upwork publishes the same job three times: as a tile on a skill page, as a record in the data embedded behind that page, and as a post of its own. The three copies disagree. The tile list stops at 10 jobs while the embedded data holds 30, and the lowest hourly rate a client will pay appears only on the post. Most of the work is knowing which copy to read.

| Field | Copy 1, the tile | Copy 2, embedded data | Copy 3, the job post |
| --- | --- | --- | --- |
| Jobs per request | 10 | 30 | 1 |
| Description | cut to one teaser line | full text | full text |
| Fixed budget | yes | yes | not in the JSON-LD |
| Hourly rate | not shown | maximum only | minimum and maximum |
| Posting time | "1 day ago" | to the second | to the millisecond |
| Proposals, interviews, invites | no | no | yes |
| Client country and join date | no | no | yes |

Everything here was measured in December 2026.

## Quick start

Create a ScrapingBee account (the trial has 1,000 free credits), then:

```bash
export SCRAPINGBEE_API_KEY="YOUR-API-KEY"
git clone https://github.com/ScrapingBee/upwork-api.git
cd upwork-api/examples
python upwork_client.py skill python web-scraping --csv jobs.csv
```

```text
python: 30 jobs read, 30 new, 1317 open in total
web-scraping: 30 jobs read, 26 new, 180 open in total
  2026-12-22T11:33  $200 fixed       Intermediate  Build a Low-Cost Newsletter Publisher Lead-Gen Syste
  2026-12-22T11:32  $550 fixed       Expert        Python/Algo Developer for Trading Software
  2026-12-22T10:27  hourly, no rate  Expert        Marketing Analytics/Web Analytics + Python + Data Sc
  ...
56 unique jobs, 10 credits
```

There is nothing to install. The Python files use the standard library and the Node file uses the built in `fetch` of Node 18.

## Which Upwork URLs are open

The [robots.txt file](https://www.upwork.com/robots.txt) decides the shape of this project. These lines matter most:

```text
User-agent: *
Disallow: /nx/
Disallow: /jobs/
Disallow: /*/jobs/search*
Disallow: /search/profiles/*
Disallow: /api*
Disallow: /freelance-jobs/fiction-writing/
Disallow: /*?page=*
Disallow: /*?q=
```

That closes the search screen, its filters, keyword queries and numbered pages. No rule covers the other `/freelance-jobs/<skill>/` pages, the posts under `/freelance-jobs/apply/`, or `/hire/<role>/`, so those are the three page types used here.

Two consequences follow. You cannot page past the 30 jobs a skill page carries, so you widen coverage by reading more skills. And you filter by keyword on your side, after the download.

## The cheapest request that returns jobs

| ScrapingBee settings | Skill page | Job post | Credits billed |
| --- | --- | --- | --- |
| `render_js=false` | 403 from Upwork | 403 from Upwork | 0 |
| `render_js=true` | works | works | 5 |
| `premium_proxy=true`, `render_js=false` | works | 403 from Upwork | 10, or 0 on failure |
| `premium_proxy=true`, `render_js=true` | works | not needed | 25 |
| `stealth_proxy=true` | works | not needed | 75 |

JavaScript rendering on the standard proxies is enough for both page types, so the scripts never ask for more. If your own runs start to fail, move up one row at a time. ScrapingBee answers a refused page with HTTP 500 and does not bill it, which makes a retry free.

## Copy 1: the tile, for an Upwork web scraper without a parser

Each visible job is a `section` with stable `data-qa` hooks. Trimmed from the Python page:

```html
<section class="air3-card air3-card-outline job-tile" data-qa="job-tile">
  <a class="up-n-link job-title h5" data-qa="job-title"
     href="/freelance-jobs/apply/Automation-Agent-Developers-Needed_~022135114213018094014/">
    AI Automation &amp; AI Agent Developers Needed</a>
  <div data-qa="hours-needed"><strong data-qa="value">Less than 30 hrs/week</strong></div>
  <div data-qa="duration"><strong data-qa="value">3 to 6 months</strong></div>
  <div data-qa="expert-level"><strong data-qa="value">Entry</strong></div>
  <p class="job-description" data-qa="job-description">I'm looking for experienced developers...</p>
  <span class="air3-token" data-qa="legacy-skill">AI Chatbot</span>
</section>
```

With [extraction rules](https://www.scrapingbee.com/documentation/data-extraction/) ScrapingBee returns JSON and you write no parsing code:

```python
import json, os, urllib.parse, urllib.request

rules = {"jobs": {
    "selector": "[data-qa='job-tile']",
    "type": "list",
    "output": {
        "title": "[data-qa='job-title']",
        "url": {"selector": "[data-qa='job-title']", "output": "@href"},
        "level": "[data-qa='expert-level'] [data-qa='value']",
        "teaser": "[data-qa='job-description']",
        "skills": {"selector": ".air3-token", "type": "list", "output": "text"},
    },
}}
query = urllib.parse.urlencode({
    "url": "https://www.upwork.com/freelance-jobs/web-scraping/",
    "extract_rules": json.dumps(rules),
})
request = urllib.request.Request(
    f"https://app.scrapingbee.com/api/v1/?{query}",
    headers={"Authorization": f"Bearer {os.environ['SCRAPINGBEE_API_KEY']}"})
jobs = json.load(urllib.request.urlopen(request, timeout=150))["jobs"]
print(len(jobs), jobs[0]["title"], jobs[0]["level"])
```

```text
10 Python Developer for Outlook Email & Excel Automation Intermediate
```

Good for a quick look. It leaves two thirds of the page behind, and the tiles sit in two columns, so document order is 1, 3, 5, 7, 9 and then 2, 4, 6, 8, 10.

## Copy 2: the embedded data, 30 jobs at once

Upwork builds these pages with Nuxt, which stores the server's data in a script tag:

```html
<script type="application/json" data-nuxt-data="nuxt-app" data-ssr="true" id="__NUXT_DATA__">
```

The content is valid JSON but not a normal tree. It is one flat array where every integer inside an object or list points to another position in the array:

```json
[{"data":1,"state":789,"_errors":808,"serverRendered":787,"path":810},["ShallowReactive",2],{"layout-visitor":3}]
```

`"data": 1` means "see item 1". Item 1 is a type wrapper that points to item 2. The core of `nuxt_payload()` in the client follows those pointers:

```python
def revive(index):
    if index < 0:
        return None                       # undefined and friends
    value = flat[index]
    if isinstance(value, dict):
        return {k: revive(v) for k, v in value.items()}
    if isinstance(value, list) and value and isinstance(value[0], str):
        return revive(value[1])           # ["ShallowReactive", 2]
    if isinstance(value, list):
        return [revive(v) for v in value]
    return value
```

The full version adds a cache, because records share values. One revived job, description and skills shortened:

```json
{
  "title": "AI Automation & AI Agent Developers Needed",
  "createdOn": "2026-12-21T20:44:31+0000",
  "ciphertext": "~022135114213018094014",
  "type": 2,
  "ontologySkills": [{"prefLabel": "Customer Service Chatbot", "slug": "customer-service-chatbot"}],
  "engagement": "Less than 30 hrs/week",
  "amount": {"currencyCode": "USD", "amount": 0},
  "maxAmount": {"amount": 37},
  "durationLabel": "3 to 6 months",
  "contractorTier": 1,
  "renewedOn": null
}
```

Four details will bite you:

- **`amount: 0` on an hourly job is not a price.** `type` 1 is fixed price and uses `amount`. `type` 2 is hourly and uses `maxAmount`. The client keeps them in separate columns.
- **`maxAmount` is often null.** In our sample of 56 jobs, 8 of the 30 hourly posts had no rate.
- **`contractorTier` is a number.** 1, 2 and 3 are the Entry, Intermediate and Expert labels on the tile.
- **The key above the job list is a build hash** (`options:asyncdata:1jaelra2bhpg7` on the day we looked). `skill_page()` searches for a block with both `jobs` and `totalJobs`.

```python
from upwork_client import skill_page

page = skill_page("react-js")
paid = [j for j in page.jobs if j.hourly_max and j.hourly_max >= 40]
print(page.total_open, len(page.jobs), len(paid))
```

## Copy 3: the job post, for pay range and competition

```bash
python upwork_client.py job "https://www.upwork.com/freelance-jobs/apply/Automation-Agent-Developers-Needed_~022135114213018094014/"
```

```json
{
  "title": "AI Automation & AI Agent Developers Needed - Contract to Hire",
  "posted": "2026-12-21T20:44:31.927Z",
  "currency": "USD",
  "unit": "HOUR",
  "pay_min": 30,
  "pay_max": 37,
  "client_country": "Argentina",
  "client_since": "Dec 21, 2026",
  "activity": {
    "Proposals": "50+",
    "Last viewed by client": "9 hours ago",
    "Interviewing": "3",
    "Invites sent": "13",
    "Unanswered invites": "8"
  },
  "credits": 5
}
```

Pay comes from the `JobPosting` JSON-LD block:

```json
"baseSalary": {
  "@type": "MonetaryAmount",
  "currency": "USD",
  "value": {"@type": "QuantitativeValue", "unitText": "HOUR", "minValue": 30, "maxValue": 37}
}
```

Do not trust the rest of that block blindly. It names Upwork as the hiring organization and gives the US as the job location, while the page shows a client in Argentina. The country therefore comes from `[data-qa="client-location"]`. The fixed price post we opened had no `baseSalary` at all, so take fixed budgets from copy 2.

The activity counts have no JSON source. They are read from the list items:

```html
<li class="ca-item"><span class="title">Proposals:</span> ... <span class="value">50+</span></li>
```

Proposals arrive as a band such as `10 to 15` or `50+`, never as an exact number.

## An Upwork job scraper that reports only what is new

`upwork_watch.py` remembers job ids between runs, filters by word and pay, and opens the first few hits for their proposal count.

```bash
python upwork_watch.py python web-scraping --match scrap,crawl --min-hourly 15 --details 2
```

```text
NEW     $300 fixed       Reddit scraper that saves top posts, comments and images int
        https://www.upwork.com/freelance-jobs/apply/Reddit-scraper-that-saves-top-posts-comments-and-images-into-clean-folders_~022135133371566261291/
        proposals 50+, client in Israel
NEW     $100 fixed       Medical & Real Estate Data Scraper Needed
        https://www.upwork.com/freelance-jobs/apply/Medical-Real-Estate-Data-Scraper-Needed_~022135146113889460433/
        proposals 10 to 15, client in Tunisia
...
22 hits, 56 ids remembered, 20 credits
```

The same command without `--details`, run again a few minutes later:

```text
0 hits, 56 ids remembered, 10 credits
```

A job whose `renewedOn` date changes is printed as `RENEWED`. Jobs without a published rate pass the pay filter, since the client may still pay it.

Reading two skills once an hour comes to 240 credits a day. Current plans are on the [pricing page](https://www.scrapingbee.com/pricing/).

## Going rates for a skill, in Node

The `/hire/<role>/` pages carry a project cost table and a few sample freelancer tiles. `upwork_rates.js` reads the table and the hourly rates, and leaves names and portraits alone.

```bash
node upwork_rates.js python-developers
```

```text
┌─────────┬──────────────────────────────────────┬─────────────────┬────────────┬────────────────────┐
│ (index) │ project                              │ range           │ unit       │ experience         │
├─────────┼──────────────────────────────────────┼─────────────────┼────────────┼────────────────────┤
│ 0       │ 'Automation or scraping script'      │ '$250-$1,500'   │ '/project' │ 'Junior to mid'    │
│ 1       │ 'Web application or REST API'        │ '$1,000-$6,000' │ '/project' │ 'Mid to senior'    │
│ 2       │ 'Data pipeline or dashboard'         │ '$750-$4,000'   │ '/project' │ 'Mid to senior'    │
│ 3       │ 'Machine learning or AI integration' │ '$1,500-$8,000' │ '/project' │ 'Senior to expert' │
│ 4       │ 'Ongoing development and support'    │ '$1,500-$5,000' │ '/project' │ 'Mid to senior'    │
└─────────┴──────────────────────────────────────┴─────────────────┴────────────┴────────────────────┘
hourly rates on the sample tiles: $35, $40, $50, $70
5 credits
```

Four tiles are a sample picked by Upwork, not a market average. The cost ranges are Upwork's own editorial figures.

## Files

| File | Job |
| --- | --- |
| `examples/upwork_client.py` | skill pages and job posts to dataclasses, CSV or JSON |
| `examples/upwork_watch.py` | new and renewed jobs since the last run |
| `examples/upwork_rates.js` | cost table and sample rates for a role |

## What stays out of reach

- Search results, saved searches and anything else behind an Upwork login. ScrapingBee's terms prohibit scraping with login credentials, and these scripts hold no session.
- Individual freelancer profiles, which this repo does not read.
- Milestones and contract records. We did not find them on the pages above.
- A complete export of one skill. Python listed 1,317 open jobs and the page carried 30.

Job posts are written by real people and may contain contact details. Store only what your use case needs.

## Other job and freelance boards

[Freelancer](https://www.scrapingbee.com/scrapers/freelancer-scraper-api/), [Fiverr](https://www.scrapingbee.com/scrapers/fiverr-scraper-api/), [Indeed](https://www.scrapingbee.com/scrapers/indeed-api/), [Glassdoor](https://www.scrapingbee.com/scrapers/glassdoor-jobs-api/), [ZipRecruiter](https://www.scrapingbee.com/scrapers/ziprecruiter-api/) and [Monster](https://www.scrapingbee.com/scrapers/monster-api/). Every request parameter used here is described in the [HTML API documentation](https://www.scrapingbee.com/documentation/).

## FAQ

### Is this the official Upwork API?

No. It reads public web pages and has no connection to Upwork's own developer program. It needs a ScrapingBee key and no Upwork account.

### Can an Upwork web scraper work without a headless browser?

Not on the standard proxies. Plain requests got a 403 on both page types. With premium proxies the skill page loaded without JavaScript, but at 10 credits it costs twice as much as rendering.

### How do I get more than 30 jobs?

Read more skill pages. Neighbouring skills overlap a little: Python and Web Scraping shared 4 jobs, so 60 records became 56 unique ones. Each page also links 16 related skills in its embedded data under `relatedJobs`.

### Can the Upwork job scraper filter by keyword or budget?

Yes, after the download. Use `--match`, `--min-hourly` and `--min-fixed` in `upwork_watch.py`. Upwork's own keyword URLs are closed by robots.txt.

### Why is the hourly rate empty on some jobs?

The client did not publish one. The scraper returns an empty value so that it never turns into a zero in your averages.

## License

MIT. See [LICENSE](LICENSE).
