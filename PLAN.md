# PLAN.md — Scraping + Data Cleanup (Bob, 2026-11-13)

## The problem
Small businesses want public listings and pages pulled into a clean,
deduped sheet or CSV — Reddit posts matching a keyword, eBay listings to
track prices, a marketplace seller's active ads. Doing it by hand is slow
and error-prone; a raw scrape is worse — missing prices, duplicate
listings, junk fields, broken URLs, no record of what was skipped or why.

## Buyer cases named in the Queue row (P6, "Scraping + Data Cleanup")
1. "Get ALL Reddit posts/comments matching a keyword" (Reddit, 2026-11-05)
2. "Scrape eBay for Funko Pop price tracking" (Reddit, 2026-11-09)
3. Scrape Marktplaats.nl seller listings — seller accounts + active
   ads/listings per seller, "potentially large quantities" (Reddit, 2026-11-13)

All three were verified in-offer on 2026-11-11 / 2026-11-13: public pages,
no login, no anti-bot circumvention. The Claude comment-analysis case
(Reddit, 2026-11-12) does NOT count — that site actively blocks automated
access — and is out of scope here.

## Scope
One n8n workflow + one error-handler workflow, plus a JavaScript mirror of
the cleaning logic with unit tests, sample inputs, and an in-n8n stub-run
driver — the same package pattern as the Marketing Attribution build.

- Fetch public listings from a configurable URL (the shipped default is
  the Hacker News Algolia search API — public, keyless, verified live
  2026-11-13; Reddit's public search JSON currently returns 403 without
  OAuth, so it is a configured source with sample data, not the default).
- Clean + validate every item: title, price, URL, seller, posted date.
  Price is required for priced sources (eBay, Marktplaats) and optional
  for Reddit posts and Hacker News stories, which have none.
- Dedupe by listing URL against the existing log and within the same batch (lookup in code; the dedupe key is the normalised URL). A row already marked Invalid in the log does not block a re-scrape.
- Enrich clean rows: price band, keyword match on the title, listing age
  in days, scrape date.
- Append clean rows to a Google Sheet; append invalid, duplicate and
  failed items to a log sheet with a reason each. Nothing disappears
  silently.
- Fetch failure is handled two ways: an HTTP error response with a body
  writes a log row with the reason instead of dying quietly; a
  network-level failure (connection refused, unparseable error page)
  stops the run at the fetch node and fires the shipped error workflow,
  which emails the owner. Unexpected node crashes also go to the error
  workflow.

## Out of scope
- Login-gated sites, paywalled pages, JavaScript-rendered pages.
- Any anti-bot circumvention (CAPTCHA solving, header spoofing, proxy
  rotation to evade blocks). If a site blocks automated access, the demo
  says so and stops.
- Real-time price alerts, checkout, or buying.
- No AI node in this workflow — cleaning, dedupe and enrichment are code,
  so there is no model to name in the tested-on line; the n8n version is
  named instead.

## Design — node list (workflow-scrape-clean.json)
1. Manual Trigger — Run Now (demo runs)
2. Schedule Trigger — Daily Scrape (09:00, the production trigger)
3. Set — Source Config (source, keyword, fetchUrl, maxItems)
4. HTTP Request — Fetch Listings (GET the public JSON, 3 retries, 30 s
   timeout, error output continues to the clean step so a failed fetch
   is logged, not lost)
5. Code — Clean & Validate (normalise fields; validate title/URL and,
   for priced sources, price; invalid items carry invalid_reason)
6. Google Sheets — Read Existing Log (the dedupe lookup source)
7. Code — Dedupe Check (reads the clean items via $('Clean & Validate');
   matches normalised URL against the log; duplicate_reason when matched)
8. IF — New & Valid? (valid AND not a duplicate)
9. Code — Enrich (price band, keyword match, age in days, scrape date)
10. Google Sheets — Append Clean Rows
11. Code — Log Invalid / Duplicate (one row per skipped item, with reason)
12. Google Sheets — Append Log Rows
13. Sticky — Start Here (setup steps, failure behaviour, known limits)

Error handler (workflow-error-handler.json):
1. Error Trigger
2. Code — Format Error (workflow name, node, message, time)
3. Gmail — Send Error Alert (placeholder address; retries 3)

## Tests
- `test_logic.js` — unit tests mirroring the three Code nodes
  (Clean & Validate, Dedupe Check, Enrich): happy path, invalid input,
  duplicate, empty fields, injection text in titles, price formats.
- `run_stub.py` — in-n8n stub runs in the local n8n (2.46.6): the shipped
  JSONs are imported as-is; per-case variants replace the trigger with
  Manual Trigger + Seed, the HTTP node with a Code stub returning sample
  listings, and the Sheets/Gmail nodes with passthrough stubs. Cases:
  Reddit happy path, eBay price tracking, Marktplaats listings, empty
  fetch, fetch failure, injection text in a title, a live Hacker News
  fetch with the real HTTP node (shipped default), a live Reddit fetch
  (recorded — currently 403 from this network), and the error
  handler with a seeded error.
- Results in TEST-RESULTS.md, including a section titled
  "n8n stub run — 2026-11-13".

## Package
`~/workspace/scraping-cleanup-build/` — PLAN.md, README.md,
TEST-RESULTS.md, build_workflows.py, test_logic.js, run_stub.py,
workflow-scrape-clean.json, workflow-error-handler.json,
sample-reddit-listings.json, sample-ebay-listings.json,
sample-marktplaats-listings.json, sample-hn-listings.json, expected-cleaned.csv,
stub-runs-2026-11-13.log.

## Repo shell needed
ForeThinq/demo-scraping-cleanup-n8n (Akshay to create — empty shell).
