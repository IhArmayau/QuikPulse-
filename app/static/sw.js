/* QuikFlo Service Worker v3.0.0 
   Hybrid SPA Edition: HTMX + Alpine.js + Dexie.js Integration
   Optimized for Offline-First Retail in Kano Markets
*/

importScripts("https://cdn.jsdelivr.net/npm/dexie@4.0.1/dist/dexie.js");

const CACHE_NAME = "quikflo-v3.0.0";
const OFFLINE_URL = "/offline-shell";

// Core assets required for the PWA Shell and SPA functionality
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
    "/static/css/input.css",
    "/static/manifest.json",
    "/static/img/icon-192.png",
    "/static/img/icon-512.png",
    "https://unpkg.com/htmx.org@1.9.10",
    "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js",
    "https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js",
    "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap"
];

// Initialize Dexie for offline persistence
const db = new Dexie("QuikFlo_Offline");
db.version(4).stores({
    outbox: "++id, type, action, url, data, timestamp",
    inventory_cache: "id, name, sku",
    branches_cache: "id, name",
    customers_cache: "id, name, phone",
    invoices: "id, invoice_number",
    pages: "url, content, is_partial" // Added is_partial to differentiate SPA fragments
});

// INSTALL: Pre-cache the shell and critical dependencies
self.addEventListener("install", event => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache =>
            Promise.allSettled(
                ASSETS_TO_CACHE.map(url =>
                    cache.add(new Request(url, { cache: "reload" })).catch(err =>
                        console.warn(`[SW] Pre-cache skip: ${url}`, err)
                    )
                )
            )
        )
    );
});

// ACTIVATE: Clean up legacy caches and reset transient page storage
self.addEventListener("activate", event => {
    event.waitUntil(
        Promise.all([
            caches.keys().then(keys =>
                Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))
            ),
            db.pages.clear()
        ])
    );
    self.clients.claim();
});

// FETCH: Intelligent routing for SPA fragments vs Full Page navigations
self.addEventListener("fetch", event => {
    if (event.request.method !== "GET") return;

    const url = new URL(event.request.url);
    const isHtmx = event.request.headers.get("HX-Request") === "true";
    const isNavigation = event.request.mode === "navigate" || isHtmx;

    // 1. STATIC ASSETS & FONTS (Cache-First)
    if (
        (url.origin === self.location.origin && (url.pathname.includes('/static/') || url.pathname.includes('/uploads/'))) ||
        url.host.includes('fonts.googleapis.com') ||
        url.host.includes('fonts.gstatic.com')
    ) {
        event.respondWith(
            caches.match(event.request).then(cached => {
                return cached || fetch(event.request).then(response => {
                    const copy = response.clone();
                    caches.open(CACHE_NAME).then(cache => cache.put(event.request, copy));
                    return response;
                });
            })
        );
        return;
    }

    // 2. DYNAMIC CONTENT & API (Network-First with Hybrid Fallbacks)
    event.respondWith((async () => {
        try {
            const networkResponse = await fetch(event.request, { credentials: "include" });

            // Detect unauthorized redirects (Session expiration)
            if (networkResponse.redirected && networkResponse.url.includes("/login")) {
                if (isNavigation) return caches.match(OFFLINE_URL);
            }

            // Cache external libraries
            if (networkResponse.ok && (url.host.includes("unpkg.com") || url.host.includes("cdnjs.cloudflare.com"))) {
                const cache = await caches.open(CACHE_NAME);
                cache.put(event.request, networkResponse.clone());
            }

            // Handle Full Navigation Caching (Standard Browser Load)
            if (event.request.mode === "navigate" && networkResponse.ok) {
                const cache = await caches.open(CACHE_NAME);
                cache.put(event.request, networkResponse.clone());
            }

            // Handle HTMX Partial Caching (SPA Fragment Load)
            if (isHtmx && networkResponse.ok) {
                const text = await networkResponse.clone().text();
                await db.pages.put({ 
                    url: event.request.url, 
                    content: text, 
                    is_partial: true,
                    timestamp: Date.now() 
                });
            }

            return networkResponse;

        } catch (err) {
            // NETWORK FAILURE FALLBACK
            const cached = await caches.match(event.request);
            if (cached && !isHtmx) return cached; // Serve full shell if available

            if (isNavigation) {
                const page = await db.pages.get(event.request.url);
                if (page) {
                    return new Response(page.content, { 
                        headers: { "Content-Type": "text/html", "X-Offline": "true" } 
                    });
                }
                return caches.match(OFFLINE_URL);
            }

            return new Response("Cloud connection lost. Verify connectivity.", { status: 503 });
        }
    })());
});

// OUTBOX SYNC: Background data push for offline transactions
async function processOutbox() {
    const pending = await db.outbox.toArray();
    if (!pending.length) return;

    broadcast({ type: "SYNC_START", count: pending.length });

    for (const item of pending) {
        try {
            let endpoint = item.url || (item.type === "invoice" ? "/api/sync" : "/customers/add_api");
            
            // Adjust endpoint for specific signature actions
            if (item.type === "signature") endpoint = `/invoices/save_signature/${item.data.invoice_id}`;

            const res = await fetch(endpoint, {
                method: "POST",
                headers: { 
                    "Content-Type": "application/json", 
                    "X-Requested-With": "XMLHttpRequest",
                    "HX-Request": "true" 
                },
                body: JSON.stringify(item.data),
                credentials: "include"
            });

            if (res.ok) {
                await db.outbox.delete(item.id);
            } else if ([401, 403].includes(res.status)) {
                // Authentication lost, stop sync to prevent data rejection
                break;
            }
        } catch (err) {
            console.error("[SW] Sync item failure:", err);
            break; 
        }
    }

    const remaining = await db.outbox.count();
    broadcast({ 
        type: remaining === 0 ? "SYNC_COMPLETED" : "SYNC_PARTIAL", 
        count: pending.length - remaining 
    });
}

// Background Sync Event Listener
self.addEventListener("sync", event => {
    if (event.tag === "sync-outbox") event.waitUntil(processOutbox());
});

// Communication from Main Thread (Alpine.js / HTMX)
self.addEventListener("message", event => {
    if (event.data?.type === "FORCE_SYNC") event.waitUntil(processOutbox());
    if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

function broadcast(msg) {
    self.clients.matchAll().then(clients => {
        clients.forEach(client => client.postMessage(msg));
    });
}
