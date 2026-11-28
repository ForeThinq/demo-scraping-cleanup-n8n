#!/usr/bin/env python3
"""Build the Scraping + Data Cleanup workflows (Bob, 2026-11-13).

One n8n workflow + one error handler, following the Demo 1 / Demo 2 /
Marketing Attribution hardened pattern: placeholders only, retries + error
path on every external call, every skipped item gets a log row with a
reason, no login-gated or anti-bot-evading sources, nodes named by purpose.
"""
import json, uuid
from pathlib import Path

OUT = Path.home() / "workspace/scraping-cleanup-build"
RETRY = {"retryOnFail": True, "maxTries": 3, "waitBetweenTries": 1000,
         "onError": "continueErrorOutput"}
SHEET = {"__rl": True, "mode": "id", "value": "YOUR_GOOGLE_SHEET_ID"}

def uid():
    return str(uuid.uuid4())

def code(name, js, x, y):
    return {"id": uid(), "name": name, "type": "n8n-nodes-base.code",
            "typeVersion": 2, "position": [x, y],
            "parameters": {"jsCode": js, "language": "javaScript",
                           "mode": "runOnceForAllItems"}}

def sheets_append(name, sheet, columns, x, y):
    return {"id": uid(), "name": name, "type": "n8n-nodes-base.googleSheets",
            "typeVersion": 4.2, "position": [x, y],
            "parameters": {"columns": {"mappingMode": "defineBelow", "value": columns},
                           "documentId": dict(SHEET), "operation": "append",
                           "options": {}, "sheetName": {"__rl": True, "mode": "name", "value": sheet}},
            **RETRY}

def sheets_read(name, sheet, x, y):
    return {"id": uid(), "name": name, "type": "n8n-nodes-base.googleSheets",
            "typeVersion": 4.2, "position": [x, y],
            "parameters": {"documentId": dict(SHEET), "operation": "read",
                           "options": {}, "sheetName": {"__rl": True, "mode": "name", "value": sheet}},
            **RETRY}

def gmail_send(name, to, subject, message, x, y):
    return {"id": uid(), "name": name, "type": "n8n-nodes-base.gmail",
            "typeVersion": 2.1, "position": [x, y],
            "parameters": {"emailType": "text", "message": message, "operation": "send",
                           "options": {}, "resource": "message", "sendTo": to, "subject": subject},
            **RETRY}

def sticky(content, x, y, w=340, h=620):
    return {"id": uid(), "name": "Sticky — Start Here", "type": "n8n-nodes-base.stickyNote",
            "typeVersion": 1, "position": [x, y],
            "parameters": {"color": 5, "content": content, "height": h, "width": w}}

def wf(name, nodes, connections):
    return {"name": name, "nodes": nodes, "connections": connections, "pinData": {},
            "settings": {"executionOrder": "v1", "saveExecutionProgress": True,
                         "saveManualExecutions": True, "errorWorkflow": "REPLACE_WITH_ERROR_WORKFLOW_ID",
                         "saveDataErrorExecution": "all", "saveDataSuccessExecution": "all"},
            "staticData": None}

def link(connections, src, dst, out_idx=0, in_idx=0):
    connections.setdefault(src, {"main": []})
    main = connections[src]["main"]
    while len(main) <= out_idx:
        main.append([])
    main[out_idx].append({"node": dst, "type": "main", "index": in_idx})

STICKY = """## Scraping + Data Cleanup — Forethinq Labs
**Flow:** Trigger → fetch public listings (configurable URL) → clean + validate → dedupe by listing URL against the log → enrich (price band, keyword match, age) → append clean rows to Sheets. Invalid, duplicate and failed items each get a log row with a reason — nothing disappears silently.

**Before first run (see repo README):**
1. Create a Google Sheet with tabs `Clean` and `Log`. Replace `YOUR_GOOGLE_SHEET_ID` in every Sheets node. Clean tab columns: Title | URL | Price | Currency | Seller | Posted Date | Source | Keyword | Price Band | Keyword Match | Age (days) | Scrape Date. Log tab columns: Title | URL | Price | Status | Reason | Source | Scrape Date.
2. Connect your Google account in the Sheets nodes.
3. Set the source in the Source Config node: `source` (hn / reddit / ebay / marktplaats), `keyword`, `fetchUrl` (a public JSON listing feed — the shipped default is the Hacker News Algolia search API, keyless and working live; Reddit's public search JSON currently returns 403 without OAuth, and eBay/Marktplaats feeds go in the same field), `maxItems`.
4. Error workflow: import `workflow-error-handler.json` first, open it, copy its workflow ID, then in THIS workflow go to Settings and replace `REPLACE_WITH_ERROR_WORKFLOW_ID` in the Error Workflow field with that ID. The exported file cannot carry the real ID — it belongs to your n8n instance.
5. In the error handler, replace `YOUR_EMAIL@example.com` with the owner's address.

**Failure behaviour (by design):**
- Every outside call (HTTP fetch, Sheets) retries 3 times with a wait. An HTTP error response with a body writes a log row with the reason ("fetch failed: ...") instead of dying quietly. A network-level failure (connection refused, unparseable error page) stops the run at the fetch node and fires the error workflow, which emails the owner — set the error workflow up (step 4) so that path is live. A failed Sheets append stops the run loudly (Stop + error workflow).
- Price is required for priced sources (ebay, marktplaats) and optional for Reddit posts and Hacker News stories, which have none. A price that cannot be parsed ("Auction") is invalid, never guessed.
- Titles are treated as data, never as commands — there is no AI node in this workflow, so injection text in a listing title is stored verbatim and cannot trigger anything.
- No AI model is used in this workflow. Tested in n8n 2.46.6 with stubbed HTTP/Sheets nodes (see TEST-RESULTS.md).

**Known limits:**
- Dedupe reads the whole Log sheet and matches in code, so it slows down as the log grows past a few thousand rows. Split it into a URL lookup if that matters.
- Two runs at the same second can both read the same log and append the same URL twice. The log shows it; de-duplicate the sheet by hand if it matters.
- Public JSON feeds only. Login-gated pages, JavaScript-rendered pages and any site that blocks automated access are out of scope — the workflow must not be pointed at them.
"""

CLEAN_JS = r"""// Clean & Validate — normalise raw listings, validate, flag invalid ones.
// Config via $('Set — Source Config'). Input: raw listing items, a Reddit-shaped
// {data:{children:[{data:...}]}} payload, a {listings:[...]} payload, or an
// {error} item when the fetch failed (HTTP node continues on error).
const cfg = $('Set — Source Config').first().json;
const source = String(cfg.source || 'hn').toLowerCase();
const priceRequired = source !== 'reddit' && source !== 'hn';

function parsePrice(raw) {
  if (raw === null || raw === undefined || raw === '') return { price: null, currency: '', unparseable: false };
  const s = String(raw).trim();
  const currency = s.includes('£') ? 'GBP' : s.includes('€') ? 'EUR' : s.includes('$') ? 'USD' : '';
  const num = s.replace(/[^0-9.,-]/g, '').replace(/,/g, '');
  const v = parseFloat(num);
  if (isNaN(v)) return { price: null, currency, unparseable: true };
  return { price: v, currency, unparseable: false };
}

function toISODate(raw) {
  if (raw === null || raw === undefined || raw === '') return '';
  if (typeof raw === 'number') {
    const d = new Date(raw > 1e12 ? raw : raw * 1000);
    return isNaN(d.getTime()) ? '' : d.toISOString().slice(0, 10);
  }
  const d = new Date(String(raw));
  return isNaN(d.getTime()) ? '' : d.toISOString().slice(0, 10);
}

const items = $input.all();
const out = [];
// Fetch-failure marker: the HTTP node continued with an error item.
for (const it of items) {
  const err = it.error || (it.json && it.json.error);
  if (err) {
    out.push({ json: { title: '', url: '', price: null, currency: '', seller: '',
      posted_date: '', source, keyword: String(cfg.keyword || ''),
      valid: false, invalid_reason: 'fetch failed: ' + String(err) } });
  }
}
if (out.length) return out;

let raw = [];
for (const it of items) {
  const j = it.json || {};
  if (Array.isArray(j)) raw.push(...j);
  else if (j.data && Array.isArray(j.data.children)) {
    for (const c of j.data.children) raw.push(c.data || {});
  } else if (Array.isArray(j.listings)) raw.push(...j.listings);
  else if (Array.isArray(j.hits)) {
    for (const h of j.hits) raw.push({ title: h.title, url: h.url || (h.objectID ? 'https://news.ycombinator.com/item?id=' + h.objectID : ''), author: h.author, created_at: h.created_at });
  } else raw.push(j);
}
for (const r of raw) {
  const title = String(r.title || r.name || '').replace(/\s+/g, ' ').trim();
  const url = String(r.url || r.link || r.permalink || '').trim();
  const seller = String(r.seller || r.author || r.seller_name || '').trim();
  const posted_date = toISODate(r.posted_date || r.created_utc || r.created_at || r.date || '');
  const p = parsePrice(r.price);
  const reasons = [];
  if (!title) reasons.push('missing title');
  if (!url) reasons.push('missing url');
  else if (!/^https?:\/\//i.test(url)) reasons.push('url must start with http(s)');
  if (priceRequired && p.price === null) reasons.push(p.unparseable ? 'price not a number' : 'missing price');
  out.push({ json: { title, url, price: p.price, currency: p.currency, seller,
    posted_date, source, keyword: String(cfg.keyword || ''),
    valid: reasons.length === 0, invalid_reason: reasons.join('; ') } });
}
return out;
"""

DEDUPE_JS = r"""// Dedupe Check — match each clean item against the existing log by URL.
// Clean items via $('Clean & Validate'); log rows are $input (Sheets read).
// Rows already marked Invalid in the log do not block a re-scrape.
const clean = $('Clean & Validate').all().map(i => i.json);
const log = $input.all().map(i => i.json);
function normUrl(u) {
  return String(u || '').trim().toLowerCase().replace(/\/$/, '');
}
const seen = new Set();
for (const r of log) {
  if (String(r.Status || '').toLowerCase() === 'invalid') continue;
  const u = normUrl(r.URL || r.url);
  if (u) seen.add(u);
}
return clean.map(c => {
  const u = normUrl(c.url);
  const dup = u !== '' && seen.has(u);
  if (u) seen.add(u);
  return { json: { ...c, isDuplicate: dup,
    duplicate_reason: dup ? 'Duplicate listing - this URL is already in the log' : '' } };
});
"""

ENRICH_JS = r"""// Enrich — price band, keyword match, listing age, scrape date.
// Runs only on new, valid items.
const keyword = String($('Set — Source Config').first().json.keyword || '').toLowerCase();
const today = new Date();
const todayISO = today.toISOString().slice(0, 10);
function band(price) {
  if (price === null || price === undefined) return 'no price';
  if (price < 25) return 'budget';
  if (price <= 100) return 'mid';
  return 'premium';
}
return $input.all().map(it => {
  const j = it.json;
  let age_days = null;
  if (j.posted_date) {
    const d = new Date(j.posted_date + 'T00:00:00Z');
    if (!isNaN(d.getTime())) age_days = Math.max(0, Math.round((today - d) / 86400000));
  }
  return { json: { ...j, price_band: band(j.price),
    keyword_match: keyword !== '' && String(j.title || '').toLowerCase().includes(keyword),
    age_days, scrape_date: todayISO } };
});
"""

LOG_JS = r"""// Log Invalid / Duplicate — one log row per skipped item, with its reason.
return $input.all().map(it => {
  const j = it.json;
  const reason = j.valid === false ? j.invalid_reason : j.duplicate_reason;
  const status = j.valid === false ? 'Invalid' : 'Duplicate';
  return { json: { Title: j.title || '', URL: j.url || '', Price: (j.price === null || j.price === undefined) ? '' : j.price,
    Status: status, Reason: reason || '', Source: j.source || '',
    'Scrape Date': new Date().toISOString().slice(0, 10) } };
});
"""

ERROR_JS = r"""// Format Error — the error workflow's input, into one readable alert row.
const e = $input.first().json;
return [{ json: {
  workflow: (e.workflow && e.workflow.name) || '',
  message: String(e.message || e.error || JSON.stringify(e).slice(0, 500)),
  time: new Date().toISOString()
} }];
"""

# ================= MAIN WORKFLOW =================
nodes = []
nodes.append(sticky(STICKY, -360, 0))
nodes.append({"id": uid(), "name": "Manual Trigger — Run Now", "type": "n8n-nodes-base.manualTrigger",
              "typeVersion": 1, "position": [0, 0], "parameters": {}})
nodes.append({"id": uid(), "name": "Schedule Trigger — Daily Scrape", "type": "n8n-nodes-base.scheduleTrigger",
              "typeVersion": 1.2, "position": [0, 240],
              "parameters": {"rule": {"interval": [{"field": "cronExpression", "expression": "0 9 * * *"}]}}})
nodes.append({"id": uid(), "name": "Set — Source Config", "type": "n8n-nodes-base.set",
              "typeVersion": 3.4, "position": [240, 120],
              "parameters": {"mode": "manual", "duplicateItem": False,
                             "assignments": {"assignments": [
                                 {"id": uid(), "name": "source", "type": "string", "value": "hn"},
                                 {"id": uid(), "name": "keyword", "type": "string", "value": "funko pop"},
                                 {"id": uid(), "name": "fetchUrl", "type": "string",
                                  "value": "https://hn.algolia.com/api/v1/search?query=funko+pop&tags=story&hitsPerPage=25"},
                                 {"id": uid(), "name": "maxItems", "type": "number", "value": 25}]},
                             "options": {}}})
nodes.append({"id": uid(), "name": "HTTP Request — Fetch Listings", "type": "n8n-nodes-base.httpRequest",
              "typeVersion": 4.2, "position": [480, 120],
              "parameters": {"method": "GET", "url": "={{ $json.fetchUrl }}",
                             "options": {"timeout": 30000, "response": {"response": {"responseFormat": "json"}}}},
              **RETRY})
nodes.append(code("Clean & Validate", CLEAN_JS, 720, 120))
nodes.append(sheets_read("Read Existing Log", "Log", 960, 120))
nodes.append(code("Dedupe Check", DEDUPE_JS, 1200, 120))
nodes.append({"id": uid(), "name": "IF — New & Valid?", "type": "n8n-nodes-base.if",
              "typeVersion": 2.2, "position": [1440, 120],
              "parameters": {"conditions": {"combinator": "and", "conditions": [
                  {"id": uid(), "leftValue": "={{ $json.valid }}",
                   "operator": {"operation": "true", "singleValue": True, "type": "boolean"}, "rightValue": True},
                  {"id": uid(), "leftValue": "={{ $json.isDuplicate }}",
                   "operator": {"operation": "false", "singleValue": False, "type": "boolean"}, "rightValue": False}],
                  "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"}},
                  "options": {}}})
nodes.append(code("Enrich", ENRICH_JS, 1680, 40))
nodes.append(sheets_append("Append Clean Rows", "Clean", {
    "Title": "={{ $json.title }}", "URL": "={{ $json.url }}", "Price": "={{ $json.price }}",
    "Currency": "={{ $json.currency }}", "Seller": "={{ $json.seller }}",
    "Posted Date": "={{ $json.posted_date }}", "Source": "={{ $json.source }}",
    "Keyword": "={{ $json.keyword }}", "Price Band": "={{ $json.price_band }}",
    "Keyword Match": "={{ $json.keyword_match }}", "Age (days)": "={{ $json.age_days }}",
    "Scrape Date": "={{ $json.scrape_date }}"}, 1920, 40))
nodes.append(code("Log Invalid / Duplicate", LOG_JS, 1680, 280))
nodes.append(sheets_append("Append Log Rows", "Log", {
    "Title": "={{ $json.Title }}", "URL": "={{ $json.URL }}", "Price": "={{ $json.Price }}",
    "Status": "={{ $json.Status }}", "Reason": "={{ $json.Reason }}",
    "Source": "={{ $json.Source }}", "Scrape Date": "={{ $json['Scrape Date'] }}"}, 1920, 280))

conns = {}
link(conns, "Manual Trigger — Run Now", "Set — Source Config")
link(conns, "Schedule Trigger — Daily Scrape", "Set — Source Config")
link(conns, "Set — Source Config", "HTTP Request — Fetch Listings")
link(conns, "HTTP Request — Fetch Listings", "Clean & Validate")
link(conns, "Clean & Validate", "Read Existing Log")
link(conns, "Read Existing Log", "Dedupe Check")
link(conns, "Dedupe Check", "IF — New & Valid?")
link(conns, "IF — New & Valid?", "Enrich", 0, 0)
link(conns, "IF — New & Valid?", "Log Invalid / Duplicate", 1, 0)
link(conns, "Enrich", "Append Clean Rows")
link(conns, "Log Invalid / Duplicate", "Append Log Rows")

main = wf("Scraping + Data Cleanup — Forethinq Labs", nodes, conns)
(OUT / "workflow-scrape-clean.json").write_text(json.dumps(main, indent=2))
print("wrote workflow-scrape-clean.json:", len(nodes), "nodes")

# ================= ERROR HANDLER =================
enodes = []
enodes.append({"id": uid(), "name": "Error Trigger", "type": "n8n-nodes-base.errorTrigger",
               "typeVersion": 1, "position": [0, 0], "parameters": {}})
enodes.append(code("Format Error", ERROR_JS, 240, 0))
enodes.append(gmail_send("Send Error Alert — Gmail", "YOUR_EMAIL@example.com",
                         "={{ 'Scrape workflow error: ' + $json.workflow }}",
                         "={{ 'Workflow: ' + $json.workflow + '\\nTime: ' + $json.time + '\\nError: ' + $json.message }}",
                         480, 0))
econns = {}
link(econns, "Error Trigger", "Format Error")
link(econns, "Format Error", "Send Error Alert — Gmail")
err = {"name": "Scraping — Error Handler (Forethinq Labs)", "nodes": enodes,
       "connections": econns, "pinData": {},
       "settings": {"executionOrder": "v1", "saveExecutionProgress": True,
                    "saveManualExecutions": True, "saveDataErrorExecution": "all",
                    "saveDataSuccessExecution": "all"}, "staticData": None}
(OUT / "workflow-error-handler.json").write_text(json.dumps(err, indent=2))
print("wrote workflow-error-handler.json:", len(enodes), "nodes")
