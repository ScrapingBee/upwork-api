// What a skill costs on Upwork, from the public /hire/<slug>/ page.
//
//   export SCRAPINGBEE_API_KEY=...
//   node upwork_rates.js python-developers
//
// Node 18+, no packages. Reads the project cost table and the hourly rates on
// the sample profile tiles. Names and portraits are left on the page.

const API = "https://app.scrapingbee.com/api/v1/";

const list = (selector, output) => ({ selector, type: "list", output });

const EXTRACT_RULES = {
  costs: list("[data-qa='hire-cost-table-row']", {
    project: "[data-qa='hire-cost-table-project-type']",
    range: "[data-qa='hire-cost-table-cost-range']",
    unit: "[data-qa='hire-cost-table-cost-unit']",
    experience: "[data-qa='hire-cost-table-experience-text']",
  }),
  rates: list("[data-qa='fl-tile-hourly-rate']", "text"),
};

async function scrape(url, retries = 4) {
  const key = process.env.SCRAPINGBEE_API_KEY;
  if (!key) throw new Error("set SCRAPINGBEE_API_KEY first");
  const query = new URLSearchParams({
    url,
    render_js: "true",
    extract_rules: JSON.stringify(EXTRACT_RULES),
  });
  for (let attempt = 1; ; attempt++) {
    const res = await fetch(`${API}?${query}`, {
      headers: { Authorization: `Bearer ${key}` },
    });
    if (res.ok) return { data: await res.json(), credits: res.headers.get("spb-cost") };
    if (![429, 500].includes(res.status) || attempt === retries) {
      throw new Error(`HTTP ${res.status} for ${url}`);
    }
    await new Promise((done) => setTimeout(done, 1000 * 2 ** attempt));
  }
}

async function main() {
  const slug = process.argv[2] || "python-developers";
  if (!/^[a-z0-9][a-z0-9.-]*$/.test(slug)) throw new Error(`bad slug ${slug}`);
  const { data, credits } = await scrape(`https://www.upwork.com/hire/${slug}/`);
  if (!data.costs.length && !data.rates.length) {
    throw new Error("neither the cost table nor the profile tiles were on the page");
  }
  if (data.costs.length) console.table(data.costs);
  const rates = data.rates
    .map((text) => Number((text.match(/\$([\d,.]+)/) || [])[1]?.replace(/,/g, "")))
    .filter((n) => n > 0)
    .sort((a, b) => a - b);
  console.log(`hourly rates on the sample tiles: ${rates.map((r) => `$${r}`).join(", ")}`);
  console.log(`${credits} credits`);
}

main().catch((err) => {
  console.error(err.message);
  process.exit(1);
});
