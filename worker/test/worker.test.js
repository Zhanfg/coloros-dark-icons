import test, { beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";

import worker, { resetMemoryStore } from "../src/index.js";

const originalFetch = globalThis.fetch;

const PNG_BYTES = new Uint8Array([
  0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0x00, 0x00, 0x00, 0x00,
]);
const WEBP_BYTES = new Uint8Array([
  0x52, 0x49, 0x46, 0x46, 0x10, 0x00, 0x00, 0x00, 0x57, 0x45, 0x42, 0x50,
  0x56, 0x50, 0x38, 0x20,
]);

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function baseEnv(overrides = {}) {
  return {
    GITHUB_TOKEN: "test-github-token-for-tests",
    GITHUB_REPO: "Zhanfg/coloros-dark-icons",
    GITHUB_LABELS: "icon-request",
    TURNSTILE_SITE_KEY: "test-site-key",
    ALLOW_NO_TURNSTILE: "1",
    ...overrides,
  };
}

function installMockFetch(options = {}) {
  const {
    searchItems = [],
    searchStatus = 200,
    createStatus = 201,
    rejectLabels = false,
    turnstileSuccess = true,
  } = options;
  const calls = [];
  let createCount = 0;

  globalThis.fetch = async (url, init = {}) => {
    const href = typeof url === "string" ? url : url.url;
    const method = (init.method || "GET").toUpperCase();
    calls.push({ url: href, method, headers: init.headers || {}, body: init.body });

    if (href.startsWith("https://api.github.com/search/issues")) {
      if (searchStatus !== 200) return json({ message: "search error" }, searchStatus);
      return json({ total_count: searchItems.length, items: searchItems }, 200);
    }

    if (href.endsWith("/issues") && method === "POST") {
      const payload = JSON.parse(init.body);
      if (rejectLabels && Array.isArray(payload.labels) && payload.labels.length > 0) {
        return json({ message: "Validation Failed" }, 422);
      }
      if (createStatus >= 400) return json({ message: "create error" }, createStatus);
      createCount += 1;
      return json(
        {
          html_url: `https://github.com/Zhanfg/coloros-dark-icons/issues/${100 + createCount}`,
          number: 100 + createCount,
          title: payload.title,
        },
        createStatus
      );
    }

    if (href.startsWith("https://challenges.cloudflare.com/turnstile/v0/siteverify")) {
      return json({ success: turnstileSuccess }, 200);
    }

    throw new Error(`Unexpected fetch: ${method} ${href}`);
  };

  return { calls, getCreateCount: () => createCount };
}

function makeSubmitRequest({
  pkg,
  appName,
  icon,
  token,
  ip = "203.0.113.10",
  userAgent = "TestBrowser/1.0",
} = {}) {
  const form = new FormData();
  if (pkg !== undefined) form.set("package_name", pkg);
  if (appName !== undefined) form.set("app_name", appName);
  if (icon) {
    form.set(
      "icon",
      new File([icon.bytes], icon.name || "icon.bin", {
        type: icon.type || "application/octet-stream",
      })
    );
  }
  if (token !== undefined) form.set("cf-turnstile-response", token);

  return new Request("https://icon-request.example/submit", {
    method: "POST",
    body: form,
    headers: {
      "CF-Connecting-IP": ip,
      "User-Agent": userAgent,
    },
  });
}

function createFakeKV() {
  const map = new Map();
  return {
    map,
    async get(key) {
      const entry = map.get(key);
      if (!entry) return null;
      if (entry.expiresAt <= Date.now()) {
        map.delete(key);
        return null;
      }
      return entry.value;
    },
    async put(key, value, options = {}) {
      const ttl = options.expirationTtl ?? 60;
      map.set(key, { value: String(value), expiresAt: Date.now() + ttl * 1000 });
    },
  };
}

beforeEach(() => {
  resetMemoryStore();
});

afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("GET / serves the minimal form with the Turnstile site key", async () => {
  const response = await worker.fetch(
    new Request("https://icon-request.example/"),
    baseEnv({ TURNSTILE_SITE_KEY: "0xTEST_SITE_KEY" })
  );
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type"), /text\/html/);
  const html = await response.text();
  assert.match(html, /<form[^>]+action="\/submit"/);
  assert.match(html, /name="package_name"[^>]*required/);
  assert.match(html, /name="app_name"/);
  assert.match(html, /name="icon"[^>]*type="file"/);
  assert.match(html, /class="cf-turnstile" data-sitekey="0xTEST_SITE_KEY"/);
  assert.match(html, /challenges\.cloudflare\.com\/turnstile\/v0\/api\.js/);
});

test("invalid package names are rejected without creating an issue", async () => {
  const { calls } = installMockFetch();
  const invalidNames = [
    "",
    "com",
    "example",
    "not a package",
    "com..example.app",
    "1com.example.app",
    "com.example.app/evil",
    ".com.example",
    "com.example.",
    "com._example.app",
    "COM.Example.App",
  ];

  for (const pkg of invalidNames) {
    const response = await worker.fetch(makeSubmitRequest({ pkg }), baseEnv());
    assert.equal(response.status, 400, `expected 400 for package: ${JSON.stringify(pkg)}`);
    const data = await response.json();
    assert.match(data.error, /package/i);
  }
  assert.equal(calls.length, 0);
});

test("oversized icon files are rejected without creating an issue", async () => {
  const { calls } = installMockFetch();
  const oversize = new Uint8Array(512 * 1024 + 1);
  oversize.set(PNG_BYTES, 0);

  const response = await worker.fetch(
    makeSubmitRequest({
      pkg: "com.example.big",
      icon: { bytes: oversize, name: "too-big.png", type: "image/png" },
    }),
    baseEnv()
  );
  assert.equal(response.status, 400);
  const data = await response.json();
  assert.match(data.error, /512/);
  assert.equal(calls.length, 0);
});

test("non-PNG/WebP files are rejected by magic bytes without creating an issue", async () => {
  const { calls } = installMockFetch();
  const cases = [
    new TextEncoder().encode("GIF89a-not-allowed"),
    new TextEncoder().encode("<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    new Uint8Array([0x89, 0x50, 0x4e, 0x47]), // truncated PNG magic
    new Uint8Array([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x41, 0x56, 0x49, 0x20]), // RIFF/AVI, not WebP
  ];

  for (const bytes of cases) {
    const response = await worker.fetch(
      makeSubmitRequest({
        pkg: "com.example.fake",
        icon: { bytes, name: "fake.png", type: "image/png" },
      }),
      baseEnv()
    );
    assert.equal(response.status, 400);
    const data = await response.json();
    assert.match(data.error, /PNG|WebP/i);
  }
  assert.equal(calls.length, 0);
});

test("duplicate open issue returns the existing URL without creating a new issue", async () => {
  const existingUrl = "https://github.com/Zhanfg/coloros-dark-icons/issues/42";
  const { calls, getCreateCount } = installMockFetch({
    searchItems: [
      {
        title: "[icon-request] com.example.app",
        html_url: existingUrl,
        state: "open",
      },
    ],
  });

  const response = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.app", appName: "Example App" }),
    baseEnv()
  );
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.equal(data.duplicate, true);
  assert.equal(data.issueUrl, existingUrl);
  assert.equal(getCreateCount(), 0);
  assert.equal(calls.some((call) => call.method === "POST" && call.url.endsWith("/issues")), false);
  assert.equal(calls.filter((call) => call.url.startsWith("https://api.github.com/search/issues")).length, 1);
});

test("same package within 7 days is deduplicated via fallback store without a second issue", async () => {
  const { getCreateCount } = installMockFetch({ searchItems: [] });
  const env = baseEnv();

  const first = await worker.fetch(
    makeSubmitRequest({
      pkg: "com.example.repeat",
      appName: "Repeat",
      icon: { bytes: PNG_BYTES, name: "icon.png", type: "image/png" },
    }),
    env
  );
  assert.equal(first.status, 201);
  const firstData = await first.json();

  const second = await worker.fetch(
    makeSubmitRequest({
      pkg: "com.example.repeat",
      appName: "Repeat",
      icon: { bytes: PNG_BYTES, name: "icon.png", type: "image/png" },
    }),
    env
  );
  assert.equal(second.status, 200);
  const secondData = await second.json();
  assert.equal(secondData.duplicate, true);
  assert.equal(secondData.issueUrl, firstData.issueUrl);
  assert.equal(getCreateCount(), 1);
});

test("valid request creates an issue with app name, UTC time, icon note, and no IP/UA", async () => {
  const { calls, getCreateCount } = installMockFetch({ searchItems: [] });
  const secretIp = "198.51.100.77";
  const secretUa = "SecretTestAgent/9.9";

  const response = await worker.fetch(
    makeSubmitRequest({
      pkg: "com.example.app",
      appName: "Example App",
      icon: { bytes: PNG_BYTES, name: "original.png", type: "image/png" },
      ip: secretIp,
      userAgent: secretUa,
    }),
    baseEnv()
  );
  assert.equal(response.status, 201);
  const data = await response.json();
  assert.equal(data.ok, true);
  assert.equal(data.duplicate, false);
  assert.match(data.issueUrl, /\/issues\/101$/);
  assert.equal(getCreateCount(), 1);

  const createCall = calls.find(
    (call) => call.method === "POST" && call.url.endsWith("/issues")
  );
  assert.ok(createCall, "expected a GitHub create-issue POST");
  assert.equal(createCall.url, "https://api.github.com/repos/Zhanfg/coloros-dark-icons/issues");
  assert.equal(createCall.headers.Authorization, "Bearer test-github-token-for-tests");

  const payload = JSON.parse(createCall.body);
  assert.equal(payload.title, "[icon-request] com.example.app");
  assert.deepEqual(payload.labels, ["icon-request"]);
  assert.match(payload.body, /com\.example\.app/);
  assert.match(payload.body, /Example App/);
  assert.match(payload.body, /UTC/);
  assert.match(payload.body, /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z/);
  assert.match(payload.body, /PNG/);
  assert.match(payload.body, /字节/);

  const serialized = JSON.stringify(payload);
  assert.equal(serialized.includes(secretIp), false, "issue payload must not contain client IP");
  assert.equal(serialized.includes(secretUa), false, "issue payload must not contain User-Agent");
  assert.equal(/user-agent/i.test(serialized), false, "issue payload must not label User-Agent");
  assert.equal(/\bip\b/i.test(serialized), false, "issue payload must not mention IP");
});

test("WebP icons are accepted and a missing icon is allowed", async () => {
  const { getCreateCount } = installMockFetch({ searchItems: [] });
  const env = baseEnv();

  const webp = await worker.fetch(
    makeSubmitRequest({
      pkg: "com.example.webp",
      icon: { bytes: WEBP_BYTES, name: "icon.webp", type: "image/webp" },
    }),
    env
  );
  assert.equal(webp.status, 201);
  const webpData = await webp.json();
  assert.equal(webpData.ok, true);

  const noIcon = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.noicon" }),
    env
  );
  assert.equal(noIcon.status, 201);
  assert.equal(getCreateCount(), 2);
});

test("Turnstile is verified via siteverify when TURNSTILE_SECRET is set", async () => {
  const env = baseEnv({
    ALLOW_NO_TURNSTILE: undefined,
    TURNSTILE_SECRET: "test-turnstile-secret",
  });
  const { calls, getCreateCount } = installMockFetch({
    searchItems: [],
    turnstileSuccess: true,
  });

  const missing = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.turnstile" }),
    env
  );
  assert.equal(missing.status, 403);
  assert.equal(calls.length, 0);

  const ok = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.turnstile", token: "valid-token" }),
    env
  );
  assert.equal(ok.status, 201);
  assert.equal(getCreateCount(), 1);

  const verifyCall = calls.find((call) =>
    call.url.startsWith("https://challenges.cloudflare.com/turnstile/v0/siteverify")
  );
  assert.ok(verifyCall, "expected siteverify request");
  assert.equal(verifyCall.method, "POST");
  const verifyBody = String(verifyCall.body);
  assert.match(verifyBody, /secret=test-turnstile-secret/);
  assert.match(verifyBody, /response=valid-token/);
});

test("failed Turnstile verification rejects the request and creates no issue", async () => {
  const env = baseEnv({
    ALLOW_NO_TURNSTILE: undefined,
    TURNSTILE_SECRET: "test-turnstile-secret",
  });
  const { getCreateCount, calls } = installMockFetch({
    searchItems: [],
    turnstileSuccess: false,
  });

  const response = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.badbot", token: "bad-token" }),
    env
  );
  assert.equal(response.status, 403);
  assert.equal(getCreateCount(), 0);
  assert.equal(calls.some((call) => call.url.includes("/search/issues")), false);
});

test("missing TURNSTILE_SECRET fails closed unless ALLOW_NO_TURNSTILE=1", async () => {
  const { calls } = installMockFetch();
  const env = baseEnv({ ALLOW_NO_TURNSTILE: undefined });
  const response = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.closed" }),
    env
  );
  assert.equal(response.status, 500);
  const data = await response.json();
  assert.match(data.error, /Turnstile/i);
  assert.equal(calls.length, 0);
});

test("IP rate limit allows 5 submissions per day then rejects the 6th", async () => {
  const { getCreateCount } = installMockFetch({ searchItems: [] });
  const env = baseEnv();
  const ip = "192.0.2.55";

  for (let i = 0; i < 5; i += 1) {
    const response = await worker.fetch(
      makeSubmitRequest({ pkg: `com.example.app${i}`, ip }),
      env
    );
    assert.equal(response.status, 201, `submission ${i + 1} should be accepted`);
  }

  const blocked = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.app5", ip }),
    env
  );
  assert.equal(blocked.status, 429);
  const data = await blocked.json();
  assert.match(data.error, /rate limit/i);
  assert.equal(getCreateCount(), 5);
});

test("labels are best-effort and creation retries without labels on 422", async () => {
  const { calls, getCreateCount } = installMockFetch({
    searchItems: [],
    rejectLabels: true,
  });

  const response = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.labels" }),
    baseEnv()
  );
  assert.equal(response.status, 201);
  assert.equal(getCreateCount(), 1);
  const createCalls = calls.filter(
    (call) => call.method === "POST" && call.url.endsWith("/issues")
  );
  assert.equal(createCalls.length, 2);
  assert.ok(JSON.parse(createCalls[0].body).labels);
  assert.equal(JSON.parse(createCalls[1].body).labels, undefined);
});

test("RATE_KV binding stores hashed-IP rate key and package dedupe key", async () => {
  const kv = createFakeKV();
  const { getCreateCount } = installMockFetch({ searchItems: [] });
  const env = baseEnv({ RATE_KV: kv });
  const ip = "203.0.113.99";

  const response = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.kv", ip }),
    env
  );
  assert.equal(response.status, 201);
  const data = await response.json();

  const keys = Array.from(kv.map.keys());
  const pkgKey = keys.find((key) => key.startsWith("pkg:"));
  const rateKey = keys.find((key) => key.startsWith("rate:"));
  assert.ok(pkgKey, "expected a package dedupe key in KV");
  assert.ok(rateKey, "expected a rate limit key in KV");
  assert.equal(kv.map.get(pkgKey).value, data.issueUrl);
  assert.equal(kv.map.get(rateKey).value, "1");
  assert.equal(rateKey.includes(ip), false, "raw IP must not be stored in KV keys");
  assert.equal(getCreateCount(), 1);

  const duplicate = await worker.fetch(
    makeSubmitRequest({ pkg: "com.example.kv", ip }),
    env
  );
  assert.equal(duplicate.status, 200);
  assert.equal((await duplicate.json()).duplicate, true);
  assert.equal(getCreateCount(), 1);
});
