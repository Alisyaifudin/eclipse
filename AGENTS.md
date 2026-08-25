# Ground Rules for Coding Agents

Rules set by the project owner. Follow these unconditionally.

## Web search: `web_search` now works via the curl provider; `ws.sh` is the fallback

- The built-in `web_search` tool is backed by the local `dsh-curl-search` provider (Bing HTML scraping, no API key, no balance) — it works again in new sessions on the `code-noweb` preset.
- If `web_search` is unavailable (older session or preset), use the free helper: `./ws.sh "your query"` (top 6 results) or `./ws.sh "your query" 10`. It scrapes Bing's HTML endpoint — no key, no account, no balance.
- Output is one block per result: `* title` then the decoded URL. Follow up with `curl -sL "URL"` to read a full page when you need its content.
- `ws.sh` lives in this repo root. If it's missing, the alternative is plain `curl` against Bing: `curl -sSL -A "Mozilla/5.0" --get --data-urlencode "q=YOUR QUERY" https://www.bing.com/search` (results are in `<li class="b_algo">` blocks; URLs are base64-wrapped in `u=a1...`).
- Caveats: use plain, specific queries (hyphens/odd tokens return junk); Bing may throttle or captcha heavy automated use — keep queries modest.

## 1. Do NOT run full `tsc`

- Do not run `tsc` (or anything that invokes it, e.g. `pnpm run build` / `pnpm run preview`, which run `tsc -b`) **unless explicitly asked**.
- If you believe you need to run `tsc`, **ask permission first** and wait for approval.
- After permission is granted, run `tsc` **exactly one time** — no repeats.
- Prefer verification via the dev server (`pnpm run dev`) or `vite build` directly, which do not run `tsc`.

## 2. Do NOT run BrowserSkill (browser tools) unless explicitly asked

- Do not use BrowserSkill / browser automation tools (browser sessions, screenshots, navigation) **unless explicitly asked**.
- If you believe you need it, **ask permission first** and wait for approval.
- After permission is granted, use it **exactly one time** — no repeats.

## 3. Do NOT run `git commit` unless explicitly asked

- Never run `git commit` (or `git commit --amend`, etc.) unless the user **explicitly asks you to commit**.
- If you think a commit is warranted, say so and wait for the user to ask — do not commit on your own.

## 4. Remind to commit after every completed feature / bug fix / chore

- Whenever you finish a feature, bug fix, or chore, **remind the user to git commit it** (suggest a sensible commit message).
- Still obey rule 3: only commit if the user then explicitly asks.

## 5. Do NOT start or stop the dev server on your own

- **Only the project owner (the user) may start or stop the dev server** (e.g. `pnpm run dev`).
- You may **suggest** turning it on or off, but never run the start/kill commands yourself.
- If you need the dev server running to verify something, ask the user to start it (or remind them it needs a restart after code changes, since the FUSE watcher misses edits).

