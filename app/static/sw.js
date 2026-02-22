/* QuikFlo Service Worker v2.4.0 (Full Offline Mode)
   Handles offline caching, dynamic GET caching, background sync,
   and auth-drop protection.
*/

/* ===========================
   Dexie via CDN
=========================== */
importScripts("https://cdn.jsdelivr.net/npm/dexie@4.0.1/dist/dexie.js");

/* ===========================
   CACHE CONFIG
=========================== */
const CACHE_NAME = "quikflo-v2.4.0";
const OFFLINE_URL = "/offline-shell";

/* Static assets to pre-cache */
const ASSETS_TO_CACHE = [
    OFFLINE_URL,
    "/dashboard",
    "/customers",
    "/invoices",
    "/inventory",
    "/analytics",
    "/static/js/tailwind.js",
    "/static/js/alpine.js",
    "/static/js/dexie.js",
    "/static/js/qrcode.js",
    "/static/js/signature_pad.js",
    "/static/css/input.css",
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
    branches: "id, name",
    pages: "url, content" // Stores dynamic GET responses for offline
});

/* ===========================
   INSTALLATION
=========================== */
self.addEventListener("install", (event) => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            return Promise.allSettled(
                ASSETS_TO_CACHE.map((url) => {
                    return fetch(url).then((response) => {
                        if (response.ok) return cache.put(url, response);
                        throw new Error(`Failed to fetch ${url}`);
                    }).catch(err => console.warn("Pre-cache warning:", url, err));
                })
            );
        })
    );
});

/* ===========================
   ACTIVATION
=========================== */
self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) => {
            return Promise.all(
                keys.filter(key => key !== CACHE_NAME)
                    .map(key => caches.delete(key))
            );
        })
    );
    self.clients.claim();
});

/* ===========================
   FETCH HANDLER
=========================== */
self.addEventListener("fetch", (event) => {
    // Protect logout offline
    if (event.request.url.includes("/logout")) {
        event.respondWith(
            fetch(event.request).catch(() =>
                new Response(JSON.stringify({ error: "Logout disabled offline" }), {
                    status: 503,
                    headers: { "Content-Type": "application/json" }
                })
            )
        );
        return;
    }

    // Only handle GET requests
    if (event.request.method !== "GET") return;

    const isNavigation = event.request.mode === "navigate" ||
        (event.request.headers.get("accept") && event.request.headers.get("accept").includes("text/html"));

    event.respondWith((async () => {
        try {
            // Network first
            const networkResponse = await fetch(event.request, { credentials: "include" });

            // If redirected to login → fallback offline
            if (networkResponse.redirected && networkResponse.url.includes("/login")) {
                if (isNavigation) return caches.match(OFFLINE_URL);
            }

            // Cache static files
            if (networkResponse.ok && event.request.url.includes("/static/")) {
                const cache = await caches.open(CACHE_NAME);
                cache.put(event.request, networkResponse.clone());
            }

            // Cache dynamic page content to Dexie
            if (isNavigation && networkResponse.ok) {
                const responseClone = networkResponse.clone();
                const text = await responseClone.text();
                await db.pages.put({ url: event.request.url, content: text });
            }

            return networkResponse;

        } catch (err) {
            // Try cache first
            const cached = await caches.match(event.request);
            if (cached) return cached;

            // Try Dexie DB for dynamic pages
            if (isNavigation) {
                const page = await db.pages.get({ url: event.request.url });
                if (page) {
                    return new Response(page.content, {
                        headers: { "Content-Type": "text/html" }
                    });
                }

                // Fallback offline shell
                const offlineShell = await caches.match(OFFLINE_URL);
                if (offlineShell) return offlineShell;
            }

            return new Response("Offline Mode: Resource not available", {
                status: 503,
                headers: { "Content-Type": "text/plain" }
            });
        }
    })());
});

/* ===========================
   BACKGROUND SYNC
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
    if (isSyncing) return;
    isSyncing = true;

    try {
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
                    // Auth failure, stop processing
                    break;
                }
            } catch (err) {
                // Connection lost during loop, stop processing
                break;
            }
        }

        const remaining = await db.outbox.count();
        broadcast({
            type: remaining === 0 ? "SYNC_COMPLETED" : "SYNC_PARTIAL",
            remaining,
            count: pending.length
        });
    } catch (dbErr) {
        console.error("Outbox processing error:", dbErr);
    } finally {
        isSyncing = false;
    }
}

/* ===========================
   EVENTS & MESSAGING
=========================== */
self.addEventListener("message", (event) => {
    if (event.data?.type === "FORCE_SYNC") event.waitUntil(processOutbox());
    if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

self.addEventListener("sync", (event) => {
    if (event.tag === "sync-outbox") {
        event.waitUntil(processOutbox());
    }
});

/* ===========================
   BROADCAST HELPER
=========================== */
function broadcast(msg) {
    self.clients.matchAll({ includeUncontrolled: true, type: 'window' }).then(clients => {
        clients.forEach(client => client.postMessage(msg));
    });
}
