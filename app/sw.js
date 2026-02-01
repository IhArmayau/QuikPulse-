/* QuikFlo Service Worker v2.3.6
   Handles offline caching, background sync, and auth-drop protection.
*/
// ✅ FIX: Use CDN for Dexie to prevent registration failure on Android
importScripts("https://unpkg.com/dexie@4.0.1/dist/dexie.js");                                  

const CACHE_NAME = "quikflo-v2.3.6";
const OFFLINE_URL = "/offline-shell";

/* CORE ASSETS */
const ASSETS_TO_CACHE = [
    OFFLINE_URL,
    "/dashboard",
    "/invoices",
    "/customers",
    "/customers/add",
    "/inventory",
    "/tracking",
    "/static/js/tailwind.js",
    "/static/js/alpine.js",
    "/static/js/dexie.js",
    "/static/js/qrcode.js",
    "/static/js/signature_pad.js",
    "/static/css/input.css",
    "/static/manifest.json",
    "/static/img/icon-192.png"
];

/* ✅ Dexie Offline DB */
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
        caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS_TO_CACHE))
    );
});

/* ===========================
   ACTIVATION
   =========================== */
self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) =>
            Promise.all(
                keys.filter((key) => key !== CACHE_NAME)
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
    if (event.request.url.includes("/logout") && !navigator.onLine) {
        event.respondWith(
            new Response(JSON.stringify({ error: "Logout disabled offline" }), {
                status: 503,
                headers: { "Content-Type": "application/json" }
            })
        );
        return;
    }

    if (event.request.method !== "GET") return;

    const isPageNavigation = event.request.mode === "navigate" ||
        event.request.headers.get("accept")?.includes("text/html");

    event.respondWith(
        (async () => {
            try {
                const networkResponse = await fetch(event.request, { credentials: "include" });
                
                if (networkResponse.redirected && networkResponse.url.includes("/login")) {
                    if (isPageNavigation) return caches.match(OFFLINE_URL);
                }

                if (networkResponse.ok) {
                    const cache = await caches.open(CACHE_NAME);
                    cache.put(event.request, networkResponse.clone());
                }
                return networkResponse;
            } catch (err) {
                const cached = await caches.match(event.request);
                if (cached) return cached;
                if (isPageNavigation) return caches.match(OFFLINE_URL);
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
    if (item.type === "customer" && item.action === "create") return "/customers/add_api";
    if (item.type === "invoice" && item.action === "create") return "/invoices/add_api";
    if (item.type === "product" && item.action === "create") return "/inventory/add_api";
    return null;
}

async function processOutbox() {
    if (isSyncing || !navigator.onLine) return;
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
        remaining: remaining,
        count: pending.length
    });
    isSyncing = false;
}

/* ===========================
   EVENTS
   =========================== */
self.addEventListener("online", () => processOutbox());

self.addEventListener("message", (event) => {
    if (event.data?.type === "FORCE_SYNC") {
        event.waitUntil(processOutbox());
    }
});

self.addEventListener("sync", (event) => {
    if (event.tag === "sync-outbox") {
        event.waitUntil(processOutbox());
    }
});

function broadcast(msg) {
    self.clients.matchAll().then((clients) => {
        clients.forEach((c) => c.postMessage(msg));
    });
}
