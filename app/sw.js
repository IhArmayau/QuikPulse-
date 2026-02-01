/* QuikFlo Service Worker v2.3.9 (Stable Fix)
   Handles offline caching, background sync, and auth-drop protection.
*/

/* ✅ Dexie via CDN */
importScripts("https://cdn.jsdelivr.net/npm/dexie@4.0.1/dist/dexie.js");

const CACHE_NAME = "quikflo-v2.3.9";
const OFFLINE_URL = "/offline-shell";

/* ===========================
   CORE STATIC ASSETS ONLY
   =========================== */
const ASSETS_TO_CACHE = [
    OFFLINE_URL,

    /* Static JS */
    "/static/js/tailwind.js",
    "/static/js/alpine.js",
    "/static/js/dexie.js",
    "/static/js/qrcode.js",
    "/static/js/signature_pad.js",

    /* Static CSS */
    "/static/css/input.css",

    /* Manifest + Icons */
    "/static/manifest.json",
    "/static/img/icon-192.png"
];

/* ===========================
   Dexie Offline DB
   =========================== */
const db = new Dexie("QuikFlo_Offline");

db.version(4).stores({
    outbox: "++id, type, action, url, data, timestamp",
    products: "id, name, sku, branch_id",
    customers: "id, name",
    branches: "id, name"
});

/* ===========================
   INSTALLATION
   =========================== */
self.addEventListener("install", (event) => {
    self.skipWaiting();

    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            return Promise.allSettled(
                ASSETS_TO_CACHE.map((url) =>
                    cache.add(url).catch((err) =>
                        console.warn("Failed to cache:", url, err)
                    )
                )
            );
        })
    );
});

/* ===========================
   ACTIVATION
   =========================== */
self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys
                    .filter((key) => key !== CACHE_NAME)
                    .map((key) => caches.delete(key))
            )
        )
    );

    self.clients.claim();
});

/* ===========================
   FETCH INTERCEPTOR
   =========================== */
self.addEventListener("fetch", (event) => {

    /* ✅ Protect logout if offline (NO navigator usage) */
    if (event.request.url.includes("/logout")) {
        event.respondWith(
            fetch(event.request).catch(() =>
                new Response(
                    JSON.stringify({ error: "Logout disabled offline" }),
                    {
                        status: 503,
                        headers: { "Content-Type": "application/json" }
                    }
                )
            )
        );
        return;
    }

    /* Only cache GET requests */
    if (event.request.method !== "GET") return;

    const isNavigation =
        event.request.mode === "navigate" ||
        event.request.headers.get("accept")?.includes("text/html");

    event.respondWith(
        (async () => {
            try {
                /* Always try network first */
                const networkResponse = await fetch(event.request, {
                    credentials: "include"
                });

                /* If redirected to login → show offline shell */
                if (
                    networkResponse.redirected &&
                    networkResponse.url.includes("/login")
                ) {
                    if (isNavigation) {
                        return caches.match(OFFLINE_URL);
                    }
                }

                /* ✅ Cache ONLY static files */
                if (
                    networkResponse.ok &&
                    event.request.url.includes("/static/")
                ) {
                    const cache = await caches.open(CACHE_NAME);
                    cache.put(event.request, networkResponse.clone());
                }

                return networkResponse;

            } catch (err) {

                /* Network failed → try cache */
                const cached = await caches.match(event.request);
                if (cached) return cached;

                /* Navigation fallback */
                if (isNavigation) {
                    return caches.match(OFFLINE_URL);
                }

                return new Response("Offline Mode: Resource not available", {
                    status: 503,
                    headers: { "Content-Type": "text/plain" }
                });
            }
        })()
    );
});

/* ===========================
   BACKGROUND SYNC ENGINE
   =========================== */

let isSyncing = false;

function resolveUrl(item) {
    if (item.url) return item.url;

    if (item.type === "customer" && item.action === "create")
        return "/customers/add_api";

    if (item.type === "invoice" && item.action === "create")
        return "/invoices/add_api";

    if (item.type === "product" && item.action === "create")
        return "/inventory/add_api";

    return null;
}

async function processOutbox() {
    if (isSyncing) return;

    isSyncing = true;

    const pending = await db.outbox.toArray();
    if (pending.length === 0) {
        isSyncing = false;
        return;
    }

    broadcast({ type: "SYNC_START", count: pending.length });

    for (const item of pending) {
        try {
            const endpoint = resolveUrl(item);
            if (!endpoint) continue;

            const res = await fetch(endpoint, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest"
                },
                body: JSON.stringify(item.data),
                credentials: "include"
            });

            if (res.ok) {
                await db.outbox.delete(item.id);
            } else if (res.status === 401 || res.status === 403) {
                break;
            }

        } catch (err) {
            break;
        }
    }

    const remaining = await db.outbox.count();

    broadcast({
        type: remaining === 0 ? "SYNC_COMPLETED" : "SYNC_PARTIAL",
        remaining,
        count: pending.length
    });

    isSyncing = false;
}

/* ===========================
   EVENTS & MESSAGING
   =========================== */

self.addEventListener("message", (event) => {

    if (event.data?.type === "FORCE_SYNC") {
        event.waitUntil(processOutbox());
    }

    if (event.data?.type === "SKIP_WAITING") {
        self.skipWaiting();
    }
});

/* Native Background Sync Support */
self.addEventListener("sync", (event) => {
    if (event.tag === "sync-outbox") {
        event.waitUntil(processOutbox());
    }
});

/* Broadcast helper */
function broadcast(msg) {
    self.clients.matchAll().then((clients) => {
        clients.forEach((client) => client.postMessage(msg));
    });
}
