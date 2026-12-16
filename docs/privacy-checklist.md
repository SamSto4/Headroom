# Privacy and security checklist

Rerun this privacy pass after any change to the web app, the mod's Enter check, the installers or export and delete.

What it checks are Headroom's rules:
- **Privacy:** everything stays on the user's computer; no account and no telemetry.
- **Reliability:** the Enter check fails open, stays under 300 ms with no network or AI model, and holds a prompt once.
- **Security:** no API keys in the repo; the dashboard is bound to 127.0.0.1 with Host checks; inputs are validated and escaped.
- **Repo rule:** synthetic fixtures only.

How it was done: five audits, each checked by a second reviewer who tried to disprove every finding:
- the network;
- the web server;
- HTML escaping;
- export and delete;
- the mod and the repo.

Of 27 findings, 25 held up. None of them sends prompt text off the computer.

## 1. Nothing leaves the computer

- [x] **The mod.** It makes no network call anywhere. The Enter check starts no program and fetches nothing, on any path; the test `the Enter check starts no program and fetches nothing` in `mod/hooks/deadline.test.ts` fails if either is added. The only program the mod starts is `headroom`, on a click of the Headroom title, with fixed arguments.
- [x] **Python.** It has no `requests`, `httpx`, sockets or mail. The only `urllib` use is the two calls to the local app in `web/server.py`.
- [x] **Calls to the local app** (the health check, and `headroom stop` with its token) never go through a proxy and never follow a redirect (fixed). Before the fix, an `HTTP_PROXY` or a system proxy received them. Test: `test_finding_and_stopping_the_app_never_goes_through_a_proxy`.
- [x] **The dashboard** loads nothing from another host. The CSP allows only `'self'`, `connect-src 'self'` and `Referrer-Policy: no-referrer` (`tests/test_web.py`).
- [x] **The meaning-search model** is downloaded only by `headroom search --get-model`. Normal search uses `local_files_only`, and the download sends the model's name, never prompt text.
- [x] **No AI calls exist yet.** The opt-in advisor and the Plan and write rewrite are not built, so the daily token cap has nothing to cap yet. **Recheck when they land.**
- [x] **The template advisor** (`src/headroom/advisor/`, `headroom advise`, the Advisor page) makes no network call and starts no program; `tests/test_advisor_privacy.py` fails if it imports a network or process module. The opt-in AI backend is still to come: **recheck this item, and the "No AI calls" item above, when it lands.** Its file, `advice.json`, is listed, exported and deleted with the other kept files.
- [x] **Installers** contact the network only while installing: astral.sh for uv, github.com for Headroom, and uv's Python download.

## 2. The dashboard (127.0.0.1, Host checks, other sites)

- [x] **Bound to 127.0.0.1 only**, on a free port by default. There is no host option and no debug mode.
- [x] **Host check on every route.** Only `127.0.0.1` and `localhost` are allowed, which stops DNS rebinding (`test_other_hosts_are_refused_everywhere`).
- [x] **A request another site starts is refused (fixed).** That means a browser request marked `Sec-Fetch-Site: cross-site` or `same-site`. So a link, form or script on another site cannot download the export or start an ingest. Typed addresses and the app's own pages still work. Tests: `test_a_request_from_another_site_is_refused` and `test_the_apps_own_pages_typed_addresses_and_tools_still_work`.
- [x] **Posts are protected.** A POST needs a JSON body and refuses a foreign `Origin`.
- [x] **`/api/stop` needs the per-run token**, which is stored in `app.json` (readable by this user only) and compared in constant time.
- [x] **Request bodies are capped at 256 KB** (413). JSON nested too deep is a 400, not a 500, and a wrong method is a plain 405. All fixed.
- [x] **Errors are short plain text**, with no paths or tracebacks.
- [x] **Fixed lists only.** Component ids, kinds and periods are matched against fixed lists, so there is no path traversal.

## 3. Inputs escaped

- [x] **Jinja autoescape is on for every template.** There is no `|safe` or `Markup`, and no server data inside a `<script>`.
- [x] **Every string from the logs is escaped** before a JS card writes it as HTML: model, project, limit, nudge and point names all go through `esc()`. `esc()` escapes `& < > " '`. Plan and write and Profile use `textContent`.
- [x] **A regression test** sends a project folder named `<img src=x onerror=...>` through Home (`test_a_hostile_project_name_is_shown_as_text`).
- [x] **Inline scripts run only with the page's own per-response nonce (fixed).** `'unsafe-inline'` is gone from `script-src`, so a missed `esc()` can no longer run script. Test: `test_inline_scripts_need_this_responses_nonce`.

## 4. The Enter check fails open

- [x] **Timeouts are tested.** Each engine call is made to never answer, and the prompt still goes through once at the limit, except a hung read of the hold log, which gives up after 100 ms so the prompt is held or sent in time as usual (`mod/hooks/deadline.test.ts`).
- [x] **Failures are tested.** These tests cover a session read, a chat id, a log write, usage or the snapshot that throws.
- [x] **A check that fails at once now takes back its hold (fixed).** Before, a refused panel write let the prompt through but left a half-made hold: the panel could still be drawn, and Send anyway could send the prompt a second time. Test: `the held panel cannot be drawn at Enter`.
- [x] **A refused tip toast never blocks the prompt** (tested).
- [x] **The mod's hold log holds no prompt text**, only scores, point names, events and nudge ids (`mod/hooks/log.ts`).
- [x] **Holds once, per Claude Code session.** The held list lasts until Claude Code restarts, by decision (`mod/README.md`).

## 5. Export and delete

- [x] **Tested end to end** through the app: the listing, view, export of one kind and of everything, the 404s, delete with its confirmation and Origin check, and deleting one kind only.
- [x] **Delete stays inside the data folder.** It removes a link, never what the link points to.
- [x] **Export and view never follow a linked file (fixed).** Before, a linked `snapshot.json` was exported and shown.
- [x] **A missing store is named (fixed).** An export whose store cannot be copied says so in `README.txt`, instead of looking complete. The store copy is now made inside the data folder.
- [x] **The export says what it holds (fixed).** The history row and the Profile page say it holds Claude Code's full logs, so it may include secrets Claude read.

## 6. The repo

- [x] **No real API keys, tokens or private keys** in tracked files or history. The three fake key-shaped strings in `tests/test_snapshot_edges.py` fail the providers' formats.
- [x] **No tracked secrets files or data.** No `.env*` file is tracked. No `*.db`, `*.sqlite` or key files are tracked, and no real user paths appear.
- [x] **Fixtures and benchmarks are synthetic.** Two real prompts that were once added word for word, `ask-plan-changed` in `tests/fixtures/golden_prompts.jsonl` and `SETUP_MESSAGES` in `tests/test_rubric_engine.py`, are now made-up stand-ins (Open, row 7).
- [x] **`.gitignore` now covers more:**
  - local Claude files: `settings.local.json`, `worktrees/` and `launch.json`;
  - stray data files: `*.db`, `mod-log/`, and a top-level `snapshot.json`, `nudges.json` or `app.json`.

## Open gaps

| # | Gap | Why it matters | Proposal |
|---|---|---|---|
| 1 | ~~Deleting "Your history" comes back at the next ingest, and Home runs an ingest each time it opens. A delete during a running ingest is also undone.~~ Done: Profile has **Pause collecting**. While it is on, ingest reads nothing (Home, Analytics and `headroom ingest`), so a deleted history stays deleted; it lasts until turned back on, and a delete waits for a running ingest in the app. The mod's own hold log is separate. | The open question "does delete stop ingest". Before the fix the answer was no, and the row text only partly said so. | Done. |
| 2 | Any program on this computer can read, export or delete the kept data through the dashboard's address; no browser is involved. | It does not matter for one user on their own Mac, because such a program can read `~/.headroom` anyway. It matters on a shared computer with other accounts. | Decided: protect export and delete only, with a secret per run set as a cookie when `headroom` opens the page; reading stays open. Still to build. |
| 3 | ~~There is no "delete everything". `app.log` and a damaged-search-cache file are not listed or deletable on Profile.~~ Done: `app.log` is a kind ("The app's log"; emptied when the running app holds it open), history includes `vectors.db.damaged`, and Profile has "Delete everything", confirmed by typing "delete everything". It keeps the installed mod and `app.json`. | A user who deletes every kind still has some files. | Done. |
| 4 | ~~The installers pipe an unpinned uv installer into the shell~~ (done: uv 0.13.12, told not to edit the PATH itself), install Headroom from unpinned `main` (still open: pin it to the release tag), ~~and run `uv tool update-shell` without asking~~ (done: both installers ask first; `HEADROOM_PATH=yes` or `no` answers ahead; with no one to ask they leave it alone and say how). | Install-time trust, and an edit to the shell start-up file without a question. | Pin Headroom to the release tag when it is made. |
| 5 | ~~A refused Enter timer plus a hung engine call leaves Enter waiting with no limit. A hung read of the mod's own log turns holds off for that chat.~~ Done: the Enter check races a `$.clock.sleep` beside its timer, and the log's read gives up after 100 ms (nothing logged until a later read answers in time) and reads at most 1 MB (a bigger file is left as it is), so holds stay on. | Both need an engine failure, so they are very unlikely. | Race the check against `$.clock.sleep`. Put the log read under a timer with a size cap. |
| 6 | Commit author emails in the development history are personal addresses. | Personal data in public history. | Decided: the public copy is published on its own, without sensitive information, so that history is never published. Use GitHub's noreply address. |
| 7 | ~~Two real prompts are in the golden set and a test, word for word.~~ Done: both are made-up stand-ins that score the same (one bypassed as a question, one held at 0 of 7), and `mod/hooks/golden-cases.ts` is regenerated. The old text stays only in the development history, so it goes with gap 6. | The synthetic-only rule. | Done; the old copies go with gap 6. |
