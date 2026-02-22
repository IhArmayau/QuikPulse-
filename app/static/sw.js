/* QuikFlo Service Worker v2.5.0
   Fix: Russian Doll removed + Offline Mode works for HTMX partials
   Updated: Only HTMX partials cached in Dexie, full pages never cached */

importScripts("https://cdn.jsdelivr.net/npm/dexie@4.0.1/dist/dexie.js");

const CACHE_NAME = "quikflo-v2.5.0";
const OFFLINE_URL = "/offline-shell";

const ASSETS_TO_CACHE = [
    OFFLINE_URL,
    "/dashboard",
    "/customers",
    "/invoices",
    "/inventory",
    "/analytics",
    "/receipt",
    "/static/js/tailwind.js",
    "/static/js/alpine.js",
    "/static/js/dexie.js",
    "/static/js/signature_pad.js",
    "/static/css/input.css",
    "/static/manifest.json",
    "/static/img/icon-192x192.png",
    "https://unpkg.com/htmx.org@1.9.10",
    "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js",
    "https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js",
    "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap"
];

/* Dexie Offline DB */
const db = new Dexie("QuikFlo_Offline");
db.version(4).stores({
    outbox: "++id, type, action, url, data, timestamp",
    inventory_cache: "id, name, sku",
    branches_cache: "id, name",
    customers_cache: "id, name, phone",
    invoices: "id, invoice_number",
    pages: "url, content"
});

/* INSTALLATION */
self.addEventListener("install", event => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache =>
            Promise.allSettled(
                ASSETS_TO_CACHE.map(url =>
                    cache.add(new Request(url, { cache: 'reload' })).catch(err =>
                        console.warn(`[SW] Initial cache skip: ${url}`)
                    )
                )
            )
        )
    );
});

/* ACTIVATION */
self.addEventListener("activate", event => {
    event.waitUntil(
        Promise.all([
            caches.keys().then(keys =>
                Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))
            ),
            db.pages.clear().then(() => console.log("[SW] Dexie pages cleared"))
        ])
    );
    self.clients.claim();
});

/* FETCH HANDLER */
self.addEventListener("fetch", event => {
    if (event.request.method !== "GET") return;

    const url = new URL(event.request.url);
    const isHtmx = event.request.headers.get("HX-Request") === "true";
    const isNavigation = event.request.mode === "navigate" || isHtmx;

    // 1. Static assets & logos → Cache-first
    if (
        (url.origin === self.location.origin && (url.pathname.includes('/static/') || url.pathname.includes('/uploads/'))) ||
        url.host.includes('fonts.googleapis.com') ||
        url.host.includes('fonts.gstatic.com')
    ) {
        event.respondWith(
            caches.match(event.request).then(cached =>
                cached || fetch(event.request).then(response => {
                    caches.open(CACHE_NAME).then(cache => cache.put(event.request, response.clone()));
                    return response;
                })
            )
        );
        return;
    }

    // 2. Navigation & API → Network-first
    event.respondWith((async () => {
        try {
            const networkResponse = await fetch(event.request, { credentials: "include" });

            if (networkResponse.redirected && networkResponse.url.includes("/login")) {
                if (isNavigation) return caches.match(OFFLINE_URL);
            }

            // Cache 3rd party scripts
            if (networkResponse.ok && (url.host.includes("unpkg.com") || url.host.includes("cdnjs.cloudflare.com"))) {
                const cache = await caches.open(CACHE_NAME);
                cache.put(event.request, networkResponse.clone());
            }

            // Save **HTMX partials only** in Dexie
            if (isHtmx && networkResponse.ok) {
                const text = await networkResponse.clone().text();
                await db.pages.put({ url: event.request.url, content: text });
            }

            return networkResponse;

        } catch (err) {
            // OFFLINE FALLBACK
            const cached = await caches.match(event.request);
            if (cached) return cached;

            if (isNavigation) {
                const page = await db.pages.get(event.request.url);
                if (page) return new Response(page.content, { headers: { "Content-Type": "text/html" } });
                return caches.match(OFFLINE_URL);
            }

            return new Response("Offline Mode: Resource unavailable", {
                status: 503,
                headers: { "Content-Type": "text/plain" }
            });
        }
    })());
});

/* BACKGROUND SYNC & OUTBOX */
async function processOutbox() {
    const pending = await db.outbox.toArray();
    if (!pending.length) return;

    broadcast({ type: "SYNC_START", count: pending.length });

    for (const item of pending) {
        try {
            let endpoint = item.url;
            if (!endpoint) {
                if (item.type === "invoice") endpoint = "/invoices/create_api";
                if (item.type === "customer") endpoint = "/customers/add_api";
                if (item.type === "signature") endpoint = `/invoices/save_signature/${item.data.invoice_id}`;
            }

            const res = await fetch(endpoint, {
                method: "POST",
                headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
                body: JSON.stringify(item.data),
                credentials: "include"
            });

            if (res.ok) await db.outbox.delete(item.id);
            else if ([401, 403].includes(res.status)) break;
        } catch (err) { break; }
    }

    const remaining = await db.outbox.count();
    broadcast({
        type: remaining === 0 ? "SYNC_COMPLETED" : "SYNC_PARTIAL",
        count: pending.length - remaining
    });
}

self.addEventListener("sync", event => { if (event.tag === "sync-outbox") event.waitUntil(processOutbox()); });
self.addEventListener("message", event => {
    if (event.data?.type === "FORCE_SYNC") event.waitUntil(processOutbox());
    if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

function broadcast(msg) {
    self.clients.matchAll().then(clients => { clients.forEach(client => client.postMessage(msg)); });
}
