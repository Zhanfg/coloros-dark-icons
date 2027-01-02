# Anonymous icon-request Worker

Cloudflare Worker that implements the anonymous icon-request flow from
[Zhanfg/coloros-dark-icons#2](https://github.com/Zhanfg/coloros-dark-icons/issues/2):
a minimal public form (`GET /`) and a submission endpoint (`POST /submit`) that
validates the request, applies anti-abuse checks, and opens a GitHub issue as a
bot so the submitter stays anonymous.

## Files

- `src/index.js` — Worker implementation (plain ES module, no build step / external deps)
- `wrangler.toml` — Worker config with placeholders; contains **no secrets**
- `test/worker.test.js` — `node --test` suite with mocked `fetch`
- `package.json` — `"type": "module"` and `npm test` script

## Behavior

### `GET /`

Serves a minimal HTML form:

- package name (required, reverse-domain)
- app name (optional, max 100 chars)
- icon file (optional, ≤512 KB, PNG or WebP magic bytes only)
- Turnstile widget using `env.TURNSTILE_SITE_KEY` (placeholder shown if unset)

### `POST /submit`

Accepts `multipart/form-data` (`package_name`, `app_name`, `icon`, `cf-turnstile-response`).

1. **Package name**: must match `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$`, max 255 chars.
2. **Icon** (optional): size ≤ 512 KB; magic bytes must be PNG (`89 50 4E 47 0D 0A 1A 0A`)
   or WebP (`RIFF....WEBP`). Content-Type is not trusted.
3. **Turnstile**: when `TURNSTILE_SECRET` is set, token is verified via
   `https://challenges.cloudflare.com/turnstile/v0/siteverify`. If the secret is
   missing, requests are rejected (fail closed) unless `ALLOW_NO_TURNSTILE=1`
   (local testing only, never use in production).
4. **Rate limit**: max 5 submissions per IP per UTC day. Uses KV binding `RATE_KV`
   when present; otherwise an in-memory fallback (clearly marked in
   `src/index.js`, not reliable in production because Worker isolates are
   ephemeral/per-instance). The IP is SHA-256 hashed before being used as a KV key.
5. **Dedupe**:
   - First searches GitHub for an open issue titled `[icon-request] <package>`
     (`GET /search/issues?q=repo:... is:issue is:open in:title "..."`), and returns
     the existing `html_url` without creating anything.
   - Then checks the 7-day same-package key `pkg:<package>` in `RATE_KV` (or the
     in-memory fallback) and returns the cached issue URL if present.
6. **Issue creation**: `POST /repos/<GITHUB_REPO>/issues` with title
   `[icon-request] <package>` and a body containing app name, UTC submission time,
   and an icon note. The body **never includes the submitter's IP address or
   User-Agent**. Labels from `GITHUB_LABELS` (default `icon-request`) are applied
   best-effort; if GitHub rejects labels (e.g. 422 because the label does not
   exist), creation retries once without labels.
7. **Response**: JSON with `issueUrl` (`201` created, `200` existing duplicate,
   `400` validation error, `403` Turnstile failure, `429` rate limit, `5xx` config/upstream error).

Notes / current limitations:

- Uploaded icon bytes are validated in memory and not persisted by this Worker
  (no R2 binding is configured here). The issue body records the detected format
  and size, and the team follows the issue #2 three-source fallback flow
  (system icon library → native icon library → app store/official source).
  Direct-to-object-storage upload + short-lived link can be added later without
  changing the issue contract.
- No secrets are committed. Only Cloudflare Worker secrets/vars hold credentials.

## Local tests

Requires Node.js 20+ (global `fetch`, `Request`, `Response`, `FormData`, `File`).
No external dependencies are needed.

```bash
cd worker
node --test
```

The tests mock `fetch` and cover invalid package rejection, oversize/non-image
rejection, duplicate returning the existing issue without creating, valid issue
creation (asserting the payload contains no IP/User-Agent), Turnstile verification,
IP rate limiting, label fallback, and the `RATE_KV` path.

## Deploy steps (not yet performed)

> Deployment is still pending Cloudflare credentials and resources. Nothing in
> this repo deploys automatically.

1. **Install/login Wrangler**

   ```bash
   cd worker
   npx wrangler login
   ```

2. **Create the KV namespace**

   ```bash
   npx wrangler kv namespace create RATE_KV
   ```

   Copy the returned namespace `id` into `wrangler.toml` under
   `[[kv_namespaces]] binding = "RATE_KV"`, replacing
   `REPLACE_WITH_RATE_KV_NAMESPACE_ID`. (Optionally add `preview_id` for local dev.)

3. **Create a Cloudflare Turnstile widget**

   - Add the site hostname(s) where the form will be served.
   - Put the **Site Key** (public) into `wrangler.toml` `[vars] TURNSTILE_SITE_KEY`
     (or set it in the Cloudflare dashboard), replacing
     `REPLACE_WITH_TURNSTILE_SITE_KEY`.
   - Keep the **Secret Key** for step 4; never commit it.

4. **Set Worker secrets**

   ```bash
   npx wrangler secret put GITHUB_TOKEN
   npx wrangler secret put TURNSTILE_SECRET
   ```

   Secret names:

   | Name | Type | Purpose |
   | --- | --- | --- |
   | `GITHUB_TOKEN` | Secret | Bot token allowed to open issues on `Zhanfg/coloros-dark-icons` only (fine-grained token / GitHub App token with `issues: write`; no other repo permissions). |
   | `TURNSTILE_SECRET` | Secret | Cloudflare Turnstile secret key used for `siteverify`. |
   | `TURNSTILE_SITE_KEY` | Var (public) | Turnstile site key rendered in the form. |
   | `GITHUB_REPO` | Var | Target repository, default `Zhanfg/coloros-dark-icons`. |
   | `GITHUB_LABELS` | Var | Comma-separated labels to try, default `icon-request`. |
   | `RATE_KV` | KV binding | Rate-limit + 7-day package dedupe storage. |
   | `ALLOW_NO_TURNSTILE` | Var (local only) | `1` skips Turnstile only when `TURNSTILE_SECRET` is unset. **Never set in production.** |

5. **(Optional) create the `icon-request` label** in the target repo so issue
   labels succeed on the first POST.

6. **Deploy**

   ```bash
   npx wrangler deploy
   ```

   Wrangler prints the Worker URL (`https://<name>.<subdomain>.workers.dev` or
   your custom route). Verify with a real submission using a test package name.

7. **Production checks**

   - Confirm `TURNSTILE_SECRET` and `TURNSTILE_SITE_KEY` are set, and
     `ALLOW_NO_TURNSTILE` is **not** set.
   - Confirm `GITHUB_TOKEN` is a secret (not a var) and has minimal issue-write scope.
   - Confirm `RATE_KV` id is filled in and the Worker can read/write it.
   - Submit a test package twice: the first should create an issue and the second
     should return the same issue URL without creating another.

## Acceptance checklist mapping to issue #2

Issue: <https://github.com/Zhanfg/coloros-dark-icons/issues/2>

| # | Issue #2 acceptance item | Implementation / test coverage | Status |
| --- | --- | --- | --- |
| 1 | Worker 表单上线，匿名提交一条测试包名能自动开出 Issue | `GET /` form in `src/index.js`; `POST /submit` creates issue via GitHub REST with `GITHUB_TOKEN`. Covered by "GET / serves the minimal form…", "valid request creates an issue…", "WebP icons are accepted…" tests. Live smoke test requires deploy + secrets. | Code done; deploy pending |
| 2 | 重复包名提交返回已有 Issue、不新建 | GitHub search for open `[icon-request] <package>` first, then 7-day `pkg:<package>` KV/memory dedupe. Covered by "duplicate open issue returns the existing URL…" and "same package within 7 days is deduplicated…" tests. | Code + tests green; live verification pending |
| 3 | 超限/非法包名/非图片文件被拒且不落 Issue | Reverse-domain regex, 512 KB cap, PNG/WebP magic-byte checks all run before any GitHub call. Covered by "invalid package names…", "oversized icon files…", "non-PNG/WebP files…" tests. | Code + tests green |
| 4 | Issue 正文不含提交者 IP/UA 等标识 | Issue body only includes package, app name, UTC time and icon note; IP is only hashed for rate-limit key. Covered by "valid request creates an issue…" test asserting payload excludes IP/User-Agent. | Code + tests green |
| — | 防滥用：Turnstile + 同 IP 每日 ≤5 次 | Turnstile `siteverify` fail-closed (unless local `ALLOW_NO_TURNSTILE=1`), per-IP UTC-day limit 5 in `RATE_KV` with in-memory fallback. Covered by Turnstile/rate-limit/KV tests. | Code + tests green; live verification pending |
| — | bot token 只放 CF Secret，不进仓库 | `wrangler.toml` contains placeholders only; token read from `env.GITHUB_TOKEN` Worker secret. | Verified no secrets in repo |

Deployment still needs: Cloudflare account/Worker deploy, `GITHUB_TOKEN` and
`TURNSTILE_SECRET` secrets, Turnstile site key, and the `RATE_KV` namespace id.
