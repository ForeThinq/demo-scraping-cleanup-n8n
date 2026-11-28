# Scraping + Data Cleanup

> A small business wants public listings pulled into a clean sheet — Reddit posts matching a keyword, eBay listings to track prices, a marketplace seller's active ads — and doing it by hand is slow while a raw scrape is messy. This demo fetches the listings, cleans and validates every item, drops the duplicates, and logs everything it skipped with the reason.

![n8n](assets/badges/n8n.svg)
![Google Sheets](assets/badges/sheets.svg)
![Gmail](assets/badges/gmail.svg)

## What this is

**What it is:** one n8n workflow (plus an error handler) that pulls public listings from a configurable JSON feed, cleans and validates each item, dedupes by listing URL, enriches the survivors with a price band, keyword match and listing age, and appends the clean rows to a Google Sheet. Invalid, duplicate and failed items each get a log row with a reason.

**What problem it exists for:** copying listings by hand is slow and error-prone, and a raw scrape is worse — missing prices, duplicate listings, junk fields, broken URLs, and no record of what was skipped or why. This demo turns the scrape into a clean, deduped sheet you can actually use for price tracking or lead lists.

**What it does, start to finish:** on a schedule (daily 09:00) or a manual run, it fetches a public JSON listing feed, normalises title, price, currency, seller and posted date, validates each item (title and URL required; price required for priced sources, optional for Reddit posts and Hacker News stories), checks each URL against the existing log and within the same batch, enriches new valid items, and appends them to the `Clean` tab. Everything else goes to the `Log` tab with a status (Invalid / Duplicate) and a reason. No AI node is used — cleaning, dedupe and enrichment are code.

**Who it is for:** a small business owner or freelancer who tracks prices or collects leads from public listings — eBay sellers, marketplace ads, Reddit keyword searches — and wants the result in a sheet without writing a scraper.

**What you get:** the workflow, an error handler, sample inputs for Reddit, eBay, Marktplaats and Hacker News, an expected-output CSV, unit tests and a full in-n8n test record. Everything runs on sample or public data; no real credentials are in the repo.

**Status:** built and tested 2026-11-13 (see [Tested on](#tested-on)). Not yet run against a real Google Sheet, a real Gmail account, or a real eBay/Marktplaats feed — see [what still needs a live test](#tested-on).

## How it works

```mermaid
flowchart LR
    A[Manual / daily 09:00] --> B[Source Config]
    B --> C[Fetch Listings<br/>HTTP, 3 retries]
    C --> D[Clean & Validate]
    D --> E[Read Existing Log]
    E --> F[Dedupe Check<br/>by URL]
    F --> G{New & Valid?}
    G -- yes --> H[Enrich]
    H --> I[Append Clean Rows]
    G -- no --> J[Log Invalid / Duplicate]
    J --> K[Append Log Rows]
```

### Main workflow (`workflow-scrape-clean.json`, 13 nodes)
Manual Trigger — Run Now + Schedule Trigger — Daily Scrape (09:00) → Set — Source Config (source, keyword, fetchUrl, maxItems) → HTTP Request — Fetch Listings (GET the public JSON, 3 retries, 30 s timeout) → Clean & Validate (normalise fields; title and URL required; price required for eBay/Marktplaats, optional for Reddit/HN; unparseable price is invalid, never guessed; Reddit `data.children`, eBay/Marktplaats `listings`, and Hacker News `hits` shapes all handled) → Read Existing Log → Dedupe Check (normalised URL against the log and within the batch; an Invalid log row does not block a re-scrape) → IF — New & Valid? → Enrich (price band budget/mid/premium/no price, keyword match on the title, age in days, scrape date) → Append Clean Rows. The no-branch goes to Log Invalid / Duplicate → Append Log Rows.

### Error handler (`workflow-error-handler.json`, 3 nodes)
Error Trigger → Format Error → Send Error Alert (Gmail). Linked from the main workflow's settings; replace `REPLACE_WITH_ERROR_WORKFLOW_ID` with the imported handler's ID (the sticky note in the workflow says how).

## Real results

Sample run (stub figures, 2026-11-13): 4 Reddit items → 2 clean, 1 invalid, 1 duplicate; 4 eBay items → 2 clean, 1 invalid ("price not a number"), 1 duplicate; 3 Marktplaats items → 2 clean, 1 invalid (bad URL). Live Hacker News fetch: 5 real stories cleaned and enriched end to end.

| Test | Result |
| --- | --- |
| Unit tests (`node test_logic.js`) | 27/27 passed |
| In-n8n stub run (9 cases: Reddit, eBay, Marktplaats, empty fetch, fetch failure, injection text, live HN fetch, live Reddit fetch, log duplicate, error handler) | 9/9 as designed, no execution errors |

Full record, including the exact log rows: [`TEST-RESULTS.md`](TEST-RESULTS.md).

## Sample input and output

eBay item in: `Funko Pop! Batman #123`, `$24.99`, `https://www.ebay.com/itm/111` → clean row out: title, URL, price 24.99, currency USD, price band `budget`, keyword match true, age 3 days. eBay item in: `Funko Pop! Auction lot`, price `Auction` → log row out: Invalid, "price not a number". See `expected-cleaned.csv` for the full expected output of the three samples.

## Failure handling

- **Invalid item** (missing title, missing or non-http URL, missing or unparseable price on a priced source): logged Invalid with the reason; nothing else runs for it.
- **Duplicate item** (URL already in the log, or twice in the same batch): logged Duplicate with the reason; it is never appended twice.
- **Fetch failure:** an HTTP error response with a body writes a log row ("fetch failed: ..."). A network-level failure (connection refused, unparseable error page) stops the run at the fetch node and fires the error workflow, which emails the owner.
- **Empty fetch:** no crash, no rows — an empty result leaves no trace by design.
- **Injection text in a title:** stored verbatim as data. There is no AI node in this workflow, so listing text cannot trigger anything.
- **Failed Sheets append:** stops the run loudly (Stop + error workflow).

## Setup

1. Create a Google Sheet with tabs `Clean` and `Log`. Replace `YOUR_GOOGLE_SHEET_ID` in every Sheets node. Clean tab columns: Title | URL | Price | Currency | Seller | Posted Date | Source | Keyword | Price Band | Keyword Match | Age (days) | Scrape Date. Log tab columns: Title | URL | Price | Status | Reason | Source | Scrape Date.
2. Connect your Google account in the Sheets nodes.
3. Set the source in the Source Config node: `source` (hn / reddit / ebay / marktplaats), `keyword`, `fetchUrl`, `maxItems`. The shipped default is the Hacker News Algolia search API (public, keyless, verified live 2026-11-13). Reddit's public search JSON currently returns 403 without OAuth — use it with a token, or point the feed at another public JSON source.
4. Error workflow: import `workflow-error-handler.json` first, copy its workflow ID, then in the main workflow go to Settings and replace `REPLACE_WITH_ERROR_WORKFLOW_ID` with that ID. In the error handler, replace `YOUR_EMAIL@example.com` with the owner's address.

## Tech stack

n8n 2.46.6 · Google Sheets · Gmail · public JSON feeds (Hacker News Algolia by default) · Node.js (unit tests). No AI model — cleaning, dedupe and enrichment are code.

## Files

| File | What it is |
| --- | --- |
| `PLAN.md` | Problem, scope, design (node list) |
| `workflow-scrape-clean.json` | Main workflow (13 nodes) |
| `workflow-error-handler.json` | Error handler (3 nodes) |
| `build_workflows.py` | Generator that builds the two workflow JSONs |
| `test_logic.js` | Unit tests mirroring the workflow logic (27 assertions) |
| `run_stub.py` | In-n8n stub-run driver |
| `TEST-RESULTS.md` | Unit results + the in-n8n stub run record + Rio's review |
| `rio-review-2026-11-13.log` | Raw log, Rio's independent review re-run |
| `stub-runs-2026-11-13.log` | Raw log, in-n8n stub run |
| `sample-reddit-listings.json` | Sample Reddit search payload |
| `sample-ebay-listings.json` | Sample eBay listings payload |
| `sample-marktplaats-listings.json` | Sample Marktplaats listings payload |
| `sample-hn-listings.json` | Sample Hacker News (Algolia) payload |
| `expected-cleaned.csv` | Expected clean output for the three sample payloads |
| `assets/badges/` | Self-hosted README badges (n8n, Google Sheets, Gmail) |

## Tested on

**Tested on 2026-11-13, n8n 2.46.6. No AI model is used in this workflow** — cleaning, dedupe and enrichment are code, so there is no model to name.

- **Tested live:** the real HTTP node against the Hacker News Algolia search API (5 real stories cleaned and enriched end to end); the Reddit 403 (recorded, see TEST-RESULTS.md); unit tests on the real logic (27/27).
- **Tested with stubbed nodes:** the HTTP fetch for Reddit/eBay/Marktplaats sample payloads, the Google Sheets read/append nodes, and the Gmail alert node (Code passthrough stubs).
- **Still needs a live test:** a real Google Sheet (append + read with real credentials); a real Gmail alert; a Reddit fetch with OAuth; an eBay/Marktplaats feed pointed at a real listing source; Akshay's local n8n import and run.

## Known limits

- Dedupe reads the whole Log sheet and matches in code, so it slows down as the log grows past a few thousand rows. Split it into a URL lookup if that matters.
- Two runs at the same second can both read the same log and append the same URL twice. The log shows it; de-duplicate the sheet by hand if it matters.
- Public JSON feeds only. Login-gated pages, JavaScript-rendered pages and any site that blocks automated access are out of scope — do not point the workflow at them. Reddit's public search JSON currently returns 403 without OAuth.
- An empty fetch leaves no trace — a run that returns zero listings appends nothing and logs nothing.
- A network-level fetch failure stops the run at the fetch node; the owner is alerted only if the error workflow is linked (setup step 4).
- Prices are parsed from text ($, £, €); a price the parser cannot read is invalid, never guessed.
