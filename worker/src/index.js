/**
 * Anonymous icon-request Cloudflare Worker for Zhanfg/coloros-dark-icons.
 *
 * GET  /        minimal HTML form (package name, app name, optional icon, Turnstile)
 * POST /submit  validates the request, applies anti-abuse checks, de-duplicates
 *               against open GitHub issues, and creates an issue as a bot.
 *
 * The created issue body never contains the submitter's IP address or User-Agent.
 * Secrets (GITHUB_TOKEN, TURNSTILE_SECRET) live in Worker secrets, never in this file.
 */

const MAX_ICON_BYTES = 512 * 1024; // 512 KB
const MAX_PACKAGE_LENGTH = 255;
const MAX_APP_NAME_LENGTH = 100;
const DEFAULT_REPO = "Zhanfg/coloros-dark-icons";
const RATE_LIMIT_PER_DAY = 5;
const RATE_TTL_SECONDS = 24 * 60 * 60;
const PACKAGE_DEDUPE_TTL_SECONDS = 7 * 24 * 60 * 60;

// Reverse-domain Android package name: at least two dot-separated segments,
// each starting with a lowercase letter and containing lowercase letters, digits or underscores.
const PACKAGE_RE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/;

const PNG_MAGIC = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const WEBP_RIFF = [0x52, 0x49, 0x46, 0x46]; // "RIFF"
const WEBP_TAG = [0x57, 0x45, 0x42, 0x50]; // "WEBP"

/**
 * In-memory fallback for rate limiting and 7-day package de-duplication.
 * Used ONLY when the RATE_KV binding is absent (local dev / tests).
 * Workers isolates are ephemeral and not shared across requests or colos,
 * so this is NOT a reliable production rate limiter — bind RATE_KV for production.
 */
const memoryStore = new Map(); // key -> { value: string, expiresAt: number }

/** Test helper: clear the in-memory fallback store. */
export function resetMemoryStore() {
  memoryStore.clear();
}

function memoryGet(key) {
  const entry = memoryStore.get(key);
  if (!entry) return null;
  if (entry.expiresAt <= Date.now()) {
    memoryStore.delete(key);
    return null;
  }
  return entry.value;
}

function memorySet(key, value, ttlSeconds) {
  memoryStore.set(key, { value, expiresAt: Date.now() + ttlSeconds * 1000 });
}

async function storeGet(env, key) {
  if (env.RATE_KV && typeof env.RATE_KV.get === "function") {
    return (await env.RATE_KV.get(key)) ?? null;
  }
  return memoryGet(key);
}

async function storePut(env, key, value, ttlSeconds) {
  if (env.RATE_KV && typeof env.RATE_KV.put === "function") {
    await env.RATE_KV.put(key, value, { expirationTtl: ttlSeconds });
    return;
  }
  memorySet(key, value, ttlSeconds);
}

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    },
  });
}

function htmlResponse(html, status = 200) {
  return new Response(html, {
    status,
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
      "referrer-policy": "no-referrer",
    },
  });
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function getClientIp(request) {
  const cfIp = request.headers.get("cf-connecting-ip");
  if (cfIp && cfIp.trim()) return cfIp.trim();
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    const first = forwarded.split(",")[0].trim();
    if (first) return first;
  }
  return "unknown";
}

async function hashIp(ip) {
  // Hash the address before using it as a storage key so raw addresses are not kept in KV.
  const bytes = new TextEncoder().encode(ip);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

async function checkAndBumpRateLimit(env, ip) {
  const day = new Date().toISOString().slice(0, 10); // UTC day
  const ipKey = await hashIp(ip);
  const key = `rate:${ipKey}:${day}`;

  let raw = null;
  try {
    raw = await storeGet(env, key);
  } catch {
    raw = null;
  }
  const count = Number.parseInt(raw || "0", 10) || 0;
  if (count >= RATE_LIMIT_PER_DAY) return { allowed: false };

  try {
    await storePut(env, key, String(count + 1), RATE_TTL_SECONDS);
  } catch {
    // Fail open on storage errors; Turnstile and package validation still apply.
  }
  return { allowed: true };
}

function isValidPackageName(pkg) {
  return (
    typeof pkg === "string" &&
    pkg.length > 0 &&
    pkg.length <= MAX_PACKAGE_LENGTH &&
    PACKAGE_RE.test(pkg)
  );
}

function detectImageFormat(bytes) {
  if (
    bytes.length >= PNG_MAGIC.length &&
    PNG_MAGIC.every((value, index) => bytes[index] === value)
  ) {
    return "PNG";
  }
  if (
    bytes.length >= 12 &&
    WEBP_RIFF.every((value, index) => bytes[index] === value) &&
    WEBP_TAG.every((value, index) => bytes[8 + index] === value)
  ) {
    return "WebP";
  }
  return null;
}

function normalizeAppName(raw) {
  if (typeof raw !== "string") return "";
  return raw
    .replace(/[\u0000-\u001f\u007f]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function escapeMarkdownText(text) {
  return text.replace(/([\\`*_{}\[\]<>])/g, "\\$1");
}

function renderForm(env) {
  const siteKey = typeof env.TURNSTILE_SITE_KEY === "string" ? env.TURNSTILE_SITE_KEY.trim() : "";
  const turnstileMarkup = siteKey
    ? `<div class="cf-turnstile" data-sitekey="${escapeHtml(siteKey)}"></div>
    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>`
    : `<p class="note">Turnstile site key (TURNSTILE_SITE_KEY) is not configured yet.</p>`;

  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Icon Request · coloros-dark-icons</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; max-width: 34rem; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }
    label { display: block; margin-top: 1rem; font-weight: 600; }
    input[type="text"], input[type="file"] { width: 100%; box-sizing: border-box; padding: .45rem; margin-top: .25rem; }
    button { margin-top: 1rem; padding: .5rem 1rem; font-size: 1rem; }
    .hint { color: #555; font-size: .85rem; margin: .25rem 0 0; }
    .note { color: #8a4b00; }
    #result { margin-top: 1rem; white-space: pre-wrap; word-break: break-all; }
  </style>
</head>
<body>
  <h1>匿名图标适配申请 / Anonymous icon request</h1>
  <p>提交后由 bot 在 GitHub 仓库开 Issue，不展示提交者身份。请先确认包名拼写正确。</p>
  <form id="request-form" method="post" action="/submit" enctype="multipart/form-data">
    <label for="package_name">包名 / Package name（必填）</label>
    <input id="package_name" name="package_name" type="text" required
      placeholder="com.example.app" pattern="[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+" autocomplete="off">
    <p class="hint">反域名格式，例如 com.example.app</p>

    <label for="app_name">应用名 / App name（可选）</label>
    <input id="app_name" name="app_name" type="text" maxlength="100" placeholder="Example App">

    <label for="icon">原图标 / Icon（可选，≤512KB，仅 PNG/WebP）</label>
    <input id="icon" name="icon" type="file" accept=".png,.webp,image/png,image/webp">

    ${turnstileMarkup}

    <button type="submit">提交申请 / Submit</button>
  </form>
  <div id="result" role="status" aria-live="polite"></div>
  <script>
    (function () {
      var form = document.getElementById("request-form");
      var result = document.getElementById("result");
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        result.textContent = "提交中… / Submitting…";
        try {
          var response = await fetch("/submit", { method: "POST", body: new FormData(form) });
          var data = await response.json().catch(function () { return {}; });
          if (response.ok && data.issueUrl) {
            result.textContent = "已提交 / Request available: ";
            var link = document.createElement("a");
            link.href = data.issueUrl;
            link.textContent = data.issueUrl;
            link.rel = "noopener noreferrer";
            result.appendChild(link);
          } else {
            result.textContent = data.error || "提交失败 / Submission failed";
          }
        } catch (err) {
          result.textContent = "提交失败 / Submission failed";
        }
      });
    })();
  </script>
</body>
</html>`;
}

function buildIssueBody({ pkg, appName, iconInfo, nowIso }) {
  const iconNote = iconInfo
    ? `提交者上传了参考图标（${iconInfo.format}，${iconInfo.size} 字节）。Worker 不持久化上传文件；请按三源降级流程（系统图标库 → 原生图标库 → 应用商店/官方源）获取原图标。`
    : "提交者未上传原图标。请按三源降级流程（系统图标库 → 原生图标库 → 应用商店/官方源）获取原图标。";

  const appNameText = appName ? escapeMarkdownText(appName) : "（未提供 / not provided）";

  return [
    "## 匿名图标适配申请 / Anonymous icon request",
    "",
    `- **包名 / Package**: \`${pkg}\``,
    `- **应用名 / App name**: ${appNameText}`,
    `- **提交时间 / Submitted (UTC)**: ${nowIso}`,
    "",
    "### 原图标 / Icon",
    iconNote,
    "",
    "---",
    "由匿名申请 Worker 自动创建。",
  ].join("\n");
}

function githubHeaders(env, extra = {}) {
  const headers = {
    Accept: "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "coloros-dark-icons-icon-request-worker",
    ...extra,
  };
  if (env.GITHUB_TOKEN) headers.Authorization = `Bearer ${env.GITHUB_TOKEN}`;
  return headers;
}

async function findExistingIssue(env, repo, pkg) {
  const wantedTitle = `[icon-request] ${pkg}`;
  const query = `repo:${repo} is:issue is:open in:title "${wantedTitle}"`;
  const url = `https://api.github.com/search/issues?q=${encodeURIComponent(query)}&per_page=20`;

  let response;
  try {
    response = await fetch(url, { headers: githubHeaders(env) });
  } catch {
    return { error: true, status: 502 };
  }
  if (!response.ok) {
    return { error: true, status: response.status === 403 || response.status === 429 ? 503 : 502 };
  }

  let data;
  try {
    data = await response.json();
  } catch {
    return { error: true, status: 502 };
  }

  const items = Array.isArray(data && data.items) ? data.items : [];
  const hit = items.find(
    (item) =>
      item &&
      typeof item.title === "string" &&
      item.title.trim().toLowerCase() === wantedTitle.toLowerCase() &&
      typeof item.html_url === "string"
  );
  return { issueUrl: hit ? hit.html_url : null };
}

async function createGitHubIssue(env, repo, pkg, body, labels) {
  if (!env.GITHUB_TOKEN) {
    return { error: "GITHUB_TOKEN is not configured", status: 500 };
  }

  const url = `https://api.github.com/repos/${repo}/issues`;
  const send = (withLabels) =>
    fetch(url, {
      method: "POST",
      headers: githubHeaders(env, { "Content-Type": "application/json" }),
      body: JSON.stringify({
        title: `[icon-request] ${pkg}`,
        body,
        ...(withLabels && labels.length > 0 ? { labels } : {}),
      }),
    });

  let response;
  try {
    response = await send(true);
  } catch {
    return { error: "GitHub API request failed", status: 502 };
  }

  // Labels are best-effort: if GitHub rejects them (e.g. missing label -> 422),
  // retry once without labels so the request still creates an issue.
  if (response.status === 422 && labels.length > 0) {
    try {
      response = await send(false);
    } catch {
      return { error: "GitHub API request failed", status: 502 };
    }
  }

  if (!response.ok) {
    return { error: "Failed to create GitHub issue", status: 502 };
  }

  let data;
  try {
    data = await response.json();
  } catch {
    return { error: "Invalid response from GitHub API", status: 502 };
  }
  if (!data || typeof data.html_url !== "string") {
    return { error: "GitHub API did not return an issue URL", status: 502 };
  }
  return { issueUrl: data.html_url, number: data.number };
}

async function verifyTurnstile(env, token, ip) {
  if (!env.TURNSTILE_SECRET) {
    if (env.ALLOW_NO_TURNSTILE === "1") {
      // Explicit local-test escape hatch; never enable in production.
      return { ok: true };
    }
    return { ok: false, status: 500, error: "Turnstile is not configured" };
  }

  if (!token) {
    return { ok: false, status: 403, error: "Missing Turnstile token" };
  }

  const form = new URLSearchParams({
    secret: env.TURNSTILE_SECRET,
    response: token,
  });
  if (ip && ip !== "unknown") form.set("remoteip", ip);

  let response;
  try {
    response = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: form,
    });
  } catch {
    return { ok: false, status: 502, error: "Turnstile verification failed" };
  }
  if (!response.ok) {
    return { ok: false, status: 502, error: "Turnstile verification failed" };
  }

  let data;
  try {
    data = await response.json();
  } catch {
    return { ok: false, status: 502, error: "Turnstile verification failed" };
  }
  if (!data || data.success !== true) {
    return { ok: false, status: 403, error: "Turnstile verification failed" };
  }
  return { ok: true };
}

async function handleSubmit(request, env) {
  const contentType = (request.headers.get("content-type") || "").toLowerCase();
  if (!contentType.includes("multipart/form-data")) {
    return jsonResponse({ error: "Expected multipart/form-data" }, 400);
  }

  let form;
  try {
    form = await request.formData();
  } catch {
    return jsonResponse({ error: "Invalid form data" }, 400);
  }

  const packageRaw = form.get("package_name") ?? form.get("package") ?? "";
  const pkg = typeof packageRaw === "string" ? packageRaw.trim() : "";
  if (!isValidPackageName(pkg)) {
    return jsonResponse(
      {
        error:
          "Invalid package name: must be a reverse-domain package name such as com.example.app (lowercase letters, digits, underscores and dots).",
      },
      400
    );
  }

  const appNameRaw = form.get("app_name") ?? form.get("app") ?? "";
  const appName = normalizeAppName(appNameRaw);
  if (appName.length > MAX_APP_NAME_LENGTH) {
    return jsonResponse({ error: `App name too long (max ${MAX_APP_NAME_LENGTH} characters)` }, 400);
  }

  const iconField = form.get("icon") ?? form.get("icon_file") ?? form.get("file");
  let iconInfo = null;
  if (iconField && typeof iconField === "object" && typeof iconField.arrayBuffer === "function") {
    const size = typeof iconField.size === "number" ? iconField.size : 0;
    if (size > 0) {
      if (size > MAX_ICON_BYTES) {
        return jsonResponse({ error: "Icon file too large (max 512 KB)" }, 400);
      }
      let buffer;
      try {
        buffer = await iconField.arrayBuffer();
      } catch {
        return jsonResponse({ error: "Could not read icon file" }, 400);
      }
      if (buffer.byteLength > MAX_ICON_BYTES) {
        return jsonResponse({ error: "Icon file too large (max 512 KB)" }, 400);
      }
      const format = detectImageFormat(new Uint8Array(buffer));
      if (!format) {
        return jsonResponse({ error: "Unsupported icon file: only PNG and WebP are allowed" }, 400);
      }
      iconInfo = { format, size: buffer.byteLength };
    }
  } else if (typeof iconField === "string" && iconField.trim() !== "") {
    return jsonResponse({ error: "Invalid icon upload" }, 400);
  }

  const ip = getClientIp(request);
  const turnstileToken = form.get("cf-turnstile-response");
  const turnstile = await verifyTurnstile(
    env,
    typeof turnstileToken === "string" ? turnstileToken : "",
    ip
  );
  if (!turnstile.ok) {
    return jsonResponse({ error: turnstile.error }, turnstile.status);
  }

  const rate = await checkAndBumpRateLimit(env, ip);
  if (!rate.allowed) {
    return jsonResponse(
      { error: `Rate limit exceeded: max ${RATE_LIMIT_PER_DAY} submissions per day` },
      429
    );
  }

  const repo = (typeof env.GITHUB_REPO === "string" && env.GITHUB_REPO.trim()) || DEFAULT_REPO;
  const labels = (typeof env.GITHUB_LABELS === "string" ? env.GITHUB_LABELS : "icon-request")
    .split(",")
    .map((label) => label.trim())
    .filter(Boolean);

  // De-duplication step 1: look for an existing open request issue on GitHub.
  const existing = await findExistingIssue(env, repo, pkg);
  if (existing.error) {
    return jsonResponse(
      { error: "Failed to check existing icon requests; please try again later" },
      existing.status || 502
    );
  }
  if (existing.issueUrl) {
    return jsonResponse(
      {
        ok: true,
        duplicate: true,
        issueUrl: existing.issueUrl,
        message: "An open request for this package already exists.",
      },
      200
    );
  }

  // De-duplication step 2: 7-day same-package cache in RATE_KV (or in-memory fallback).
  const packageKey = `pkg:${pkg}`;
  let cachedIssueUrl = null;
  try {
    cachedIssueUrl = await storeGet(env, packageKey);
  } catch {
    cachedIssueUrl = null;
  }
  if (cachedIssueUrl) {
    return jsonResponse(
      {
        ok: true,
        duplicate: true,
        issueUrl: cachedIssueUrl,
        message: "This package was already requested within the last 7 days.",
      },
      200
    );
  }

  const nowIso = new Date().toISOString();
  const issueBody = buildIssueBody({ pkg, appName, iconInfo, nowIso });
  const created = await createGitHubIssue(env, repo, pkg, issueBody, labels);
  if (created.error) {
    return jsonResponse({ error: created.error }, created.status || 502);
  }

  try {
    await storePut(env, packageKey, created.issueUrl, PACKAGE_DEDUPE_TTL_SECONDS);
  } catch {
    // Issue was created; failing to cache it must not turn success into an error.
  }

  return jsonResponse(
    {
      ok: true,
      duplicate: false,
      issueUrl: created.issueUrl,
      issueNumber: created.number,
      message: "Icon request created.",
    },
    201
  );
}

export default {
  async fetch(request, env = {}) {
    const url = new URL(request.url);

    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
      return htmlResponse(renderForm(env));
    }
    if (request.method === "GET" && url.pathname === "/healthz") {
      return jsonResponse({ ok: true });
    }
    if (request.method === "POST" && url.pathname === "/submit") {
      return handleSubmit(request, env);
    }
    return jsonResponse({ error: "Not found" }, 404);
  },
};
