"""Frontend harness for webui/index.html.  **macOS only.**

The page ships one inline <script>. There is no build step and no Node
dependency, so rather than add one, this pulls that script out of the HTML and
runs *the real code* against a hand-written DOM stub under JavaScriptCore, via
``osascript -l JavaScript``. That binary is macOS-only, which is why this is a
standalone script and not a unittest module -- ``unittest discover`` must not
pick it up and fail the suite on Linux or CI.

It boots the page five times: fresh, reopened with saved settings, seeded with
stale settings, with a finished job, and with imported cookies. When Node is
available it also checks asynchronous file reads and upload responses.

Run from the repository root::

    uv run python webui/tests/ui_harness.py

Exits non-zero if any assertion fails. Because the DOM is stubbed, this checks
behaviour (state, wiring, persistence), never rendering.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HTML = Path(__file__).resolve().parent.parent / "index.html"
script = re.search(r"<script>(.*)</script>", HTML.read_text(), re.S).group(1)

PRELUDE = r"""
const out = [];
function log(...a) { out.push(a.join(" ")); }
function check(name, cond, extra) {
  log((cond ? "PASS" : "FAIL") + " :: " + name + (extra ? "  [" + extra + "]" : ""));
}

class El {
  constructor(id) {
    this.id = id; this._html = ""; this._text = ""; this.value = "";
    this.disabled = false; this.checked = false; this.style = {};
    this.children = []; this.scrollTop = this.scrollHeight = this.clientHeight = 0;
    this._classes = new Set(); this._listeners = {};
    this.classList = {
      add: (c) => this._classes.add(c),
      remove: (c) => this._classes.delete(c),
      contains: (c) => this._classes.has(c),
    };
  }
  addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); }
  scrollIntoView() {}
  set textContent(v) { this._text = String(v); }   // the real setter coerces
  get textContent() { return this._text; }
  fire(ev) {
    (this._listeners[ev] || []).forEach((fn) => fn());
    if (ev === "change" && this.onchange) this.onchange();
  }
  set innerHTML(v) {
    this._html = v;
    const ids = /id="([^"]+)"/g;
    let match;
    while ((match = ids.exec(v))) DOM[match[1]] = new El(match[1]);
    if (this.id === "queueCard") {
      this.children = [];
      const sections = /<details[^>]*id="([^"]+)" open>[\s\S]*?<tbody id="([^"]+)">([\s\S]*?)<\/tbody>/g;
      while ((match = sections.exec(v))) {
        const section = DOM[match[1]];
        section.open = true;
        this.children.push(section);
        const body = DOM[match[2]];
        const rows = /<tr[^>]*id="([^"]+)"/g;
        let row;
        while ((row = rows.exec(match[3]))) body.insertBefore(DOM[row[1]], null);
      }
    } else if (v === "") {
      this.children = [];
    }
  }
  get innerHTML() { return this._html; }
  get childElementCount() { return this.children.length; }
  get rows() { return this.children; }
  insertBefore(child, reference) {
    if (child.parentNode) {
      const siblings = child.parentNode.children;
      siblings.splice(siblings.indexOf(child), 1);
    }
    child.parentNode = this;
    const index = reference ? this.children.indexOf(reference) : this.children.length;
    this.children.splice(index, 0, child);
  }
  // a <select> shows its first <option> until told otherwise
  appendChild(c) { this.children.push(c); if (!this.value && c.value) this.value = c.value; }
}

const DOM = {};
for (const id of ["fieldChips","namePreviewWrap","namePreview","date_format","startBtn",
                  "links","image_format","video_preference","proxy","progressCard",
                  "resultBanner","barFill","progressTitle","downloadDir",
                  "stProgress","stSuccess","stSkipped","stFailed","resetBtn","overwrite",
                  "failedBox","failedCount","failedList","retryBtn",
                  "queueCard",
                  "cookieFile","cookieFileBtn","cookieFileStatus","removeCookiesBtn"]) DOM[id] = new El(id);

// mirror the defaults the markup ships with
DOM.image_format.value = "AUTO";
DOM.video_preference.value = "resolution";

const _store = __SEED__;
const KEY = "xhs-webui-settings-v2";
const localStorage = {
  getItem: (k) => (k in _store ? _store[k] : null),
  setItem: (k, v) => { _store[k] = String(v); },
  removeItem: (k) => { delete _store[k]; },
};
const document = { getElementById: (id) => DOM[id], createElement: (t) => new El("__" + t) };
const location = { reload: () => { _store.__reloaded = "1"; } };
const window = {}; const alert = () => {}; let fetch = () => {};
const setInterval = () => {}; const clearInterval = () => {};
"""

RUN1 = """
const chips = () => DOM.fieldChips.children;
const clickChip = (label) => chips().find((c) => c.innerHTML.startsWith(label)).onclick();
const preview = () => DOM.namePreviewWrap._classes.has("warn")
  ? DOM.namePreviewWrap.textContent : DOM.namePreview.textContent;

check("default preview uses _ separator and dotted time",
  preview() === "2024-01-31_18.30.45_柴柴在东京_京都の紅葉🍁完全ガイド.jpg", preview());

// Deselect all three defaults -- the old code snapped back to defaults here.
clickChip("Publish time"); clickChip("Author name"); clickChip("Title");
check("all fields can be deselected", selected.length === 0, JSON.stringify(selected));
check("empty selection warns", DOM.namePreviewWrap._classes.has("warn"));
check("empty selection disables start", DOM.startBtn.disabled === true);

// Title can now be made the FIRST field -- the reported bug.
clickChip("Title"); clickChip("Publish time");
check("title can be selected first", JSON.stringify(selected) === '["title","publish_time"]', JSON.stringify(selected));
check("start re-enabled", DOM.startBtn.disabled === false);
check("preview reflects new order", preview() === "京都の紅葉🍁完全ガイド_2024-01-31_18.30.45.jpg", preview());

DOM.date_format.value = "date_compact";
DOM.date_format.fire("change");
check("date format applies to preview", preview() === "京都の紅葉🍁完全ガイド_20240131.jpg", preview());
check("date format is sent to the API", collectOptions().date_format === "date_compact");
check("date select populated", DOM.date_format.children.length === 8);

// Persistence: editing any watched input writes through to localStorage.
DOM.overwrite.checked = true; DOM.overwrite.fire("change");
DOM.proxy.value = "http://127.0.0.1:7890"; DOM.proxy.fire("input");

const saved = JSON.parse(localStorage.getItem(KEY) || "null");
check("settings were persisted", saved !== null);
check("chip order persisted", JSON.stringify(saved.name_fields) === '["title","publish_time"]');
check("date format persisted", saved.date_format === "date_compact");
check("toggle persisted", saved.overwrite === true);
check("links are NOT persisted", !("links" in saved), Object.keys(saved).join(","));
check("no cookie field is persisted", !("cookie" in saved), Object.keys(saved).join(","));

const snapshot = localStorage.getItem(KEY);

// Reset clears storage and reloads.
resetSettings();
check("reset clears storage", localStorage.getItem(KEY) === null);
check("reset reloads the page", _store.__reloaded === "1");

return JSON.stringify({ log: out, saved: snapshot });
"""

RUN2 = """
const preview = () => DOM.namePreview.textContent;
check("chip order restored", JSON.stringify(selected) === '["title","publish_time"]', JSON.stringify(selected));
check("date format restored", DOM.date_format.value === "date_compact", DOM.date_format.value);
check("text input restored", DOM.proxy.value === "http://127.0.0.1:7890", DOM.proxy.value);
check("toggle restored", DOM.overwrite.checked === true);
check("preview rebuilt from restored state", preview() === "京都の紅葉🍁完全ガイド_20240131.jpg", preview());
check("restored state re-enables start", DOM.startBtn.disabled === false);
return JSON.stringify({ log: out });
"""

RUN3 = """
check("stale select value ignored", DOM.date_format.value === "datetime", DOM.date_format.value);
check("unknown name field dropped", JSON.stringify(selected) === '["title"]', JSON.stringify(selected));
check("corrupt entry does not break boot", DOM.image_format.value === "AUTO", DOM.image_format.value);
return JSON.stringify({ log: out });
"""

RUN4 = """
const hidden = (id) => DOM[id]._classes.has("hidden");
const job = (over) => Object.assign(
  { failed: 0, skipped: 0, success: 3, file_count: 5, size_bytes: 2048,
    output_dir: "/repo/Downloads", failed_links: [] }, over);

// A clean run: no retry affordance, and the destination is stated.
done(job({}));
check("clean run hides the retry box", hidden("failedBox"));
check("clean run names the destination", DOM.resultBanner.innerHTML.indexOf("/repo/Downloads") !== -1);
check("clean run counts saved files", DOM.resultBanner.innerHTML.indexOf("<b>5</b> file(s)") !== -1);
check("clean run title", DOM.progressTitle.textContent === "✅ Done");

// Skips are reported rather than silently dropped.
done(job({ skipped: 4, success: 1 }));
check("skips are surfaced", DOM.resultBanner.innerHTML.indexOf("4 link(s) already downloaded") !== -1, DOM.resultBanner.innerHTML);

// A partial run: failures listed, retry offered.
const bad = ["https://www.xiaohongshu.com/explore/aaa", "https://xhslink.com/bbb"];
done(job({ failed: 2, success: 3, failed_links: bad }));
check("failures reveal the retry box", !hidden("failedBox"));
check("failed count shown", DOM.failedCount.textContent === "2");
check("failed links are listed", DOM.failedList.innerHTML.indexOf("xhslink.com/bbb") !== -1);
check("retry label pluralises", DOM.retryBtn.textContent === "↻ Retry 2 failed links", DOM.retryBtn.textContent);
check("title flags the failures", DOM.progressTitle.textContent === "⚠️ Finished with failures");

// Singular wording for a lone failure.
done(job({ failed: 1, success: 1, failed_links: ["https://xhslink.com/bbb"] }));
check("retry label singular", DOM.retryBtn.textContent === "↻ Retry 1 failed link", DOM.retryBtn.textContent);

// Retry re-runs only the failed links.
DOM.links.value = "the original batch of ten links";
DOM.retryBtn.onclick();
check("retry loads only the failed links", DOM.links.value === "https://xhslink.com/bbb", DOM.links.value);
check("retry starts a job", running === true);
check("retry is disabled while running", DOM.retryBtn.disabled === true);
check("start is disabled while running", DOM.startBtn.disabled === true);

// A total failure (status=error) still offers the retry.
finish(false, "Nothing was downloaded.");
renderFailed({ failed_links: bad });
check("total failure still offers retry", !hidden("failedBox"));

// The queue table shows one row per link, with per-row state.
done(job({ links: [
  { link: "https://www.xiaohongshu.com/explore/aaa", state: "done", updated_at: 2, detail: "", files: 5, size: 2048, logs: ["Saved <image>"] },
  { link: "https://xhslink.com/bbb", state: "failed", detail: "error_code=300031", files: 0, size: 0, logs: ["Could not resolve"] },
  { link: "hello prose", state: "ignored", detail: "not a XiaoHongShu link", files: 0, size: 0 },
  { link: "https://www.xiaohongshu.com/explore/aaa", state: "working", updated_at: 4 },
  { link: "https://xhslink.com/ccc", state: "done", updated_at: 3, files: 1, size: 1024 },
]}));
const groupedRowOrder = () => DOM.queueCard.children.flatMap(section => {
  const state = section.id.replace("queueGroup-", "");
  return hidden(section.id) ? [] : [section.id, ...DOM["queueRows-" + state].rows.map(row => row.id)];
}).join();
check("rows are grouped and the newest completed link comes first", groupedRowOrder() ===
      "queueGroup-working,queueRow3,queueGroup-done,queueRow4,queueRow0,queueGroup-failed,queueRow1,queueGroup-ignored,queueRow2");
check("queue rows carry their state", DOM.queueRow1.className === "st-failed" &&
                                       DOM.queueRow2.className === "st-ignored");
check("failed queue row explains itself", DOM.queueDetail1.textContent === "error_code=300031");
check("done queue row shows file stats", DOM.queueDetail0.textContent.indexOf("5 file(s)") !== -1);
check("each console shows its link's output", DOM.queueLog0.textContent === "Saved <image>" &&
                                             DOM.queueLog1.textContent === "Could not resolve");
check("rows without output hide the console", hidden("queueLog2"));
const consoleEl = DOM.queueLog0;
consoleEl.scrollHeight = 200;
consoleEl.clientHeight = 100;
consoleEl.scrollTop = 20;
DOM["queueGroup-done"].open = false;
renderQueue({ links: [
  { state: "done", updated_at: 5, files: 5, size: 2048, logs: ["Saved <image>", "Another line"] },
  { state: "failed" },
  { state: "ignored" },
  { state: "done", updated_at: 6, files: 2, size: 1024 },
  { state: "done", updated_at: 3, files: 1, size: 1024 },
]});
check("poll updates preserve the console and scroll position", DOM.queueLog0 === consoleEl &&
      consoleEl.scrollTop === 20 && consoleEl.textContent.indexOf("Another line") !== -1);
check("updated rows move within and between status groups", groupedRowOrder() ===
      "queueGroup-done,queueRow3,queueRow0,queueRow4,queueGroup-failed,queueRow1,queueGroup-ignored,queueRow2");
check("expander counts update when a link changes status", DOM["queueCount-done"].textContent === "(3)" &&
      DOM["queueCount-failed"].textContent === "(1)" && hidden("queueGroup-working"));
check("polling leaves each expander in its own state", !DOM["queueGroup-done"].open &&
      DOM["queueGroup-failed"].open);
check("queue is visible when it has rows", !hidden("queueCard"));
done(job({}));  // no per-link data -> no queue
check("queue hides without rows", hidden("queueCard") && DOM.queueCard.innerHTML === "");

// The overwrite toggle reaches the API; the always-on behaviours are sent on.
DOM.overwrite.checked = true;
check("overwrite is sent to the API", collectOptions().overwrite === true);
const sent = collectOptions();
check("always-on options are sent on",
  sent.write_mtime === true && sent.include_metadata === true &&
  sent.image_download === true && sent.video_download === true && sent.live_download === true);
check("removed options are not sent",
  !("folder_name" in sent) && !("author_archive" in sent) && !("folder_mode" in sent),
  Object.keys(sent).join(","));
return JSON.stringify({ log: out });
"""


RUN5 = """
setCookieFile("exported-cookie-content", 3);
check("imported cookies sent to jobs", collectOptions().cookies_txt === "exported-cookie-content");
check("no cookie string is sent", !("cookie" in collectOptions()));
check("remove enabled for active file", !DOM.removeCookiesBtn.disabled);
check("upload button goes green while cookies are active", DOM.cookieFileBtn._classes.has("active"));
check("upload button says Replace", DOM.cookieFileBtn.textContent.includes("Replace"));
check("active cookie count shown", DOM.cookieFileStatus.textContent.includes("3"));
check("active cookies turn the status green", DOM.cookieFileStatus._classes.has("ok"));
saveSettings();
const saved = JSON.parse(localStorage.getItem(KEY));
check("uploaded file is not persisted", !("cookies_txt" in saved));
check("cookie never reaches storage", !("cookie" in saved), Object.keys(saved).join(","));
importingCookies = true;
syncStartBtn();
check("cannot start or retry while import is pending", DOM.startBtn.disabled && DOM.retryBtn.disabled);
removeCookieFile();
check("remove discards file contents", !("cookies_txt" in collectOptions()));
check("remove disables the remove button", DOM.removeCookiesBtn.disabled);
check("remove resets the upload button", !DOM.cookieFileBtn._classes.has("active") && DOM.cookieFileBtn.textContent.includes("Upload"));
check("remove resets status", DOM.cookieFileStatus.textContent === "No cookies configured");
check("remove clears the green status", !DOM.cookieFileStatus._classes.has("ok"));
check("remove restores start button", !DOM.startBtn.disabled);
return JSON.stringify({ log: out });
"""


RUN6 = """
const pick = (content, size = content.length) => {
  DOM.cookieFile.files = [{ size, text: async () => content }];
};
fetch = async () => ({ ok: true, json: async () => ({ count: 2 }) });
pick("first-export");
await importCookieFile();
check("file is read and validated before activation", collectOptions().cookies_txt === "first-export");
check("upload finishes and start is enabled", !importingCookies && !DOM.startBtn.disabled);
check("file input resets for reimport", DOM.cookieFile.value === "");
fetch = async () => ({ ok: false, json: async () => ({ detail: "Invalid cookie file" }) });
pick("bad-export");
await importCookieFile();
check("invalid replacement retains previous cookies", collectOptions().cookies_txt === "first-export");
check("invalid replacement explains active state", DOM.cookieFileStatus.textContent.includes("Previous cookies remain active"));
let requests = 0;
fetch = async () => { requests++; throw new Error("Should not upload"); };
pick("oversized", 1024 * 1024 + 1);
await importCookieFile();
check("oversized file rejected before upload", requests === 0 && DOM.cookieFileStatus.textContent.includes("1 MiB"));
let complete;
fetch = () => new Promise((resolve) => { complete = resolve; });
pick("pending-export");
const pending = importCookieFile();
await Promise.resolve();
check("start disabled during validation", DOM.startBtn.disabled);
removeCookieFile();
complete({ ok: true, json: async () => ({ count: 1 }) });
await pending;
check("late response cannot restore removed cookies", !("cookies_txt" in collectOptions()));
check("start restored after pending import removed", !DOM.startBtn.disabled);
return JSON.stringify({ log: out });
"""


def run(tests: str, seed: dict) -> dict:
    # JXA reserves a global `$`, so run the page script inside a function scope.
    js = "(function(){\n" + PRELUDE.replace("__SEED__", json.dumps(seed)) + script + tests + "\n})()"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
    r = subprocess.run(["osascript", "-l", "JavaScript", fh.name], capture_output=True, text=True)
    Path(fh.name).unlink(missing_ok=True)
    if r.returncode != 0:
        raise SystemExit(f"JS error:\n{r.stderr}")
    return json.loads(r.stdout)


KEY = "xhs-webui-settings-v2"

results: list[str] = []


def boot(label: str, tests: str, seed: dict) -> dict:
    print(f"--- {label}")
    outcome = run(tests, seed)
    print("\n".join(outcome["log"]))
    results.extend(outcome["log"])
    print()
    return outcome


KEY = "xhs-webui-settings-v2"

first = boot("boot 1: fresh browser, drive the UI", RUN1, {})
boot("boot 2: reopened with the saved settings", RUN2, {KEY: first["saved"]})
stale = json.dumps({"name_fields": ["title", "no_such_field"], "date_format": "%Y/%m/%d",
                    "proxy": 42, "image_format": "GIF"})
boot("boot 3: storage holds stale/corrupt values from an older build", RUN3, {KEY: stale})
boot("boot 4: failed links, retry and skip reporting", RUN4, {})
boot("boot 5: cookie import, removal and non-persistence", RUN5, {})

# Optional Node check for async file reads/fetches; the JXA runner above checks
# synchronous page behavior without requiring Node.
if shutil.which("node"):
    js = "(async function(){\n" + PRELUDE.replace("__SEED__", "{}") + script + RUN6 + "\n})().then(console.log)"
    result = subprocess.run(["node", "-e", js], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(f"Async JS error:\n{result.stderr}")
    outcome = json.loads(result.stdout)
    print("--- async cookie upload")
    print("\n".join(outcome["log"]))
    results.extend(outcome["log"])

failures = [line for line in results if line.startswith("FAIL")]
print(f"{len(results) - len(failures)} passed, {len(failures)} failed")
sys.exit(1 if failures else 0)
