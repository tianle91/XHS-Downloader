# XHS-Downloader · Batch Web UI

A self-contained web interface for **batch downloading** XiaoHongShu / RedNote
works with rich file naming options. Files are written **straight to a folder on
disk** — one folder per link, all inside a single download directory.

It is inspired by tools like [dlbunny](https://dlbunny.com/en/xhs) and is built
directly on top of the existing `source.XHS` engine — no engine code is
modified. **All feature code lives inside this `webui/` folder.**

The screenshots show a sample five-link batch. Each status section can be expanded
or collapsed independently, and its heading shows the current link count.

![Early in the batch, one link is saved, one is downloading, and three are waiting](screenshot-progress-early.jpg)

<details>
<summary>Later progress and finished batch</summary>

![Later in the batch, Completed is collapsed and still shows a count of two](screenshot-progress-late.jpg)

![Finished batch with an expired link, its console output, and the retry button](screenshot-finished.jpg)

</details>

Building on it? See [`AGENTS.md`](AGENTS.md).

## Features

- **Batch input** — paste many links at once (spaces or new lines). Supports
  `explore`, `discovery/item`, `user/profile` and `xhslink.com` short links.
  Invalid text is ignored automatically.
- **A folder per link** — every link downloads into its own folder, named after
  the link **exactly as you pasted it**, inside one shared download directory
  (`<repo>/Downloads` by default). The scheme, `www.` and the query string are
  stripped, so `https://www.xiaohongshu.com/explore/65a1b2c3?xsec_token=…`
  becomes `xiaohongshu.com_explore_65a1b2c3`, and `http://xhslink.com/o/3Gx5N7WOIHi`
  becomes `xhslink.com_o_3Gx5N7WOIHi` — a short link is *not* renamed to the
  canonical URL it redirects to.
- **Already-downloaded links are skipped** — because a link maps to a stable
  folder name (the dated `xsec_token` is ignored), re-running a batch only
  fetches what is missing. Tick **Re-download links already saved** to force it.
- **Partial failures are recoverable** — links that could not be downloaded are
  listed when the job ends, with a **Retry failed links** button that re-runs
  only those. A link that downloads nothing leaves no folder behind, so it is
  never mistaken for "already done".
- **File name builder** — click fields (publish time, author, title, likes,
  tags, …) in the order you want them; an example file name updates live. Click
  a field again to remove it; clear them all to start a new order from scratch.
- **Date format** — render the publish/update time fields as
  `2024-01-31_18:30:45`, `2024-01-31`, `20240131`, `2024.01.31`, `2024-01`,
  `31-01-2024`, … It applies to file names and `metadata.json`; file mtimes are
  always the exact publish timestamp.
- **Format control** — choose image format (AUTO / PNG / WEBP / HEIC / AVIF,
  AUTO by default) and video quality preference (resolution / bitrate / size).
- **Always-on behaviour** — images, videos and live photos are always
  downloaded, file mtimes always carry the publish date, and every work gets a
  `metadata.json` describing it; none of these is a toggle here.
- **Advanced** — proxy, and cookies via a Netscape-format **cookies.txt**
  browser export, which is the only way to supply them (there is no paste
  field). Replace the file with another export, or remove it; imported cookies
  retain their domain and path.
- **Remembered settings** — every option above is saved in your browser and
  restored next time. The pasted links are not (their `xsec_token` goes stale).
  *Reset to defaults* in the page header clears them.
  Uploaded cookie files stay in memory for the open page and are not restored
  after a reload.
- **Live progress** — a MeTube-style queue table with one row per link (waiting /
  working / done / skipped / failed / ignored), plus an aggregate progress bar,
  saved/skipped/failed counts and a live log.

## Running

From the repository root:

```bash
uv run python -m webui
```

`uv run` installs/syncs the project dependencies into the virtual environment on
first use, so no separate install step is needed. If you manage the environment
yourself (`pip install -r requirements.txt`), plain `python -m webui` works too.

Then open <http://127.0.0.1:5557>.

> **That's the only command you need.** The Web UI runs the `XHS` engine
> **in-process**, so you do **not** have to start `uv run python main.py api`
> (the `:5556` REST server) or any other mode first.

## Importing cookies.txt

1. Install a cookie-export extension, e.g.
   [Get cookies.txt Locally](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc).
   In **incognito** it must be explicitly allowed: Chrome → Extensions →
   *Get cookies.txt Locally* → Details → enable **Allow in incognito**.
2. Open XiaoHongShu / RedNote and export its cookies in **Netscape cookies.txt
   format** (what that extension produces by default). A logged-out session is
   enough for high-resolution video; log in only for restricted content.
3. Open **Advanced (Cookie & proxy)** and choose the file under
   **Upload cookies.txt** (up to 1 MiB).
4. Wait for **Cookies active** — the status line turns **green** once the
   expected XiaoHongShu / RedNote entries are found — then start a download or
   retry failed links.

Choose another file to replace the active cookies, or click **Remove cookies**
to stop using cookies. Reloading the page also clears the imported file.
Cookies already submitted with a running job remain in use until that job ends.

Only unexpired cookies for the engine's XiaoHongShu / RedNote and short-link
domains are used. The raw file is sent to your local Web UI server for
validation and with each submitted job; it is not written to disk or saved in
browser storage. Cookie values are not shown in import status or job logs.
If cookies expire, export a fresh file and import it again.

## Helper scripts

[`scripts/`](scripts/) holds small helpers for feeding links into the batch box.
[`scripts/apple_notes_xhslinks.sh`](scripts/apple_notes_xhslinks.sh) (macOS)
prints every XiaoHongShu / RedNote work link found in your Apple Notes
(`xhslink.com` short links plus `explore` / `discovery/item` URLs on
`xiaohongshu.com` and `rednote.com`), ready to paste — handy after sharing
posts to Notes from an iPhone. See
[`scripts/README.md`](scripts/README.md).

## Where files go

Everything lands in one directory, `<repo>/Downloads` unless you say otherwise:

```
Downloads/
├── xiaohongshu.com_explore_65a1b2c3/
│   ├── 2024-01-31_18.30.45_柴柴在东京_京都の紅葉🍁完全ガイド.jpg
│   └── metadata.json                       # describes the work
└── xhslink.com_o_3Gx5N7WOIHi/
    ├── 2024-02-02_09.15.00_拉面爱好者_一人食拉面🍜.mp4
    └── metadata.json
```

The **file name format** options apply *inside* each folder. The folder name
itself always comes from the link you pasted, so you can find a work again by
searching for the link you copied.

Text that is not a link is ignored, so you can paste links with prose around
them.

Re-running a batch skips any link whose folder already holds files, so you can
paste the same list again and only fetch what is missing. **Re-download links
already saved** overrides that; it writes new files alongside whatever is
already in the folder rather than emptying it first.

## Configuration

| Variable                 | Default             | Description             |
| ------------------------ | ------------------- | ----------------------- |
| `XHS_WEBUI_HOST`         | `127.0.0.1`         | Bind host               |
| `XHS_WEBUI_PORT`         | `5557`              | Bind port               |
| `XHS_WEBUI_DOWNLOAD_DIR` | `<repo>/Downloads`  | Where files are written |

`XHS_WEBUI_DOWNLOAD_DIR` may be absolute, or relative to the repository root.
The resolved path is shown at the top of the page.

> The default host `127.0.0.1` keeps the server local-only. Set
> `XHS_WEBUI_HOST=0.0.0.0` if you intentionally want to expose it on your
> network — note that the download directory is chosen by the *server*, never by
> the browser, so a remote client cannot pick where files land.

## Your settings, and your Cookie

The form is remembered **in your browser only**. The server keeps no per-user
state, so nothing is shared between browsers and there is no settings file to
back up. Your `settings.json` is never read or written, and the Web UI cannot
mark works as "already downloaded" for the TUI/CLI.

> **Cookies travel only by file.** An imported cookies.txt lives in the page's
> memory until you remove it or reload — it is never written to browser
> storage, and the form offers no paste field for one. High-resolution video
> does **not** require a logged-in account, so a logged-out export is enough
> for most users. Use *Reset to defaults* to clear the remembered form options.

## Notes & limitations

- A Cookie is not required, but improves reliability and unlocks
  high-resolution video. Without one, some works may return low-resolution
  files or fail with `403`.
- **Retries happen at two levels.** The engine already retries each HTTP request
  and each file download internally (`max_retry`, default 5, so up to six
  attempts) — the Web UI inherits that and does not change it. *Retry failed
  links* is the outer level: it re-runs whole links that still failed after the
  engine gave up, which is what you want for an expired `xsec_token` or a `403`
  you have since fixed by importing a fresh cookies.txt. Retrying a genuinely
  dead link will simply fail again.
- XHS links carry a dated `xsec_token`; use freshly-copied links for best
  results.
- Jobs run one at a time. The engine is a process-wide singleton with shared
  HTTP clients, so concurrent jobs would trample each other; they queue instead.
- For personal, authorised use only. Respect XiaoHongShu's terms and the
  original creators' rights.
