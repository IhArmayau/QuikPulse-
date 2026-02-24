/* QuikFlo Service Worker v2.6.3
   Features: HTMX Caching, Dexie Outbox, Offline Receipt Support, PWA Ready */

importScripts("https://cdn.jsdelivr.net/npm/dexie@4.0.1/dist/dexie.js");

const CACHE_NAME = "quikflo-v2.6.3"; // Incremented version
const OFFLINE_URL = "/offline-shell";

const ASSETS_TO_CACHE = [
    OFFLINE_URL,
    "/dashboard",
    "/customers",
    "/invoices",
    "/inventory",
    "/analytics",
    "/invoices/receipt/offline", // <--- ADDED: Route for the offline receipt shell
    "/static/js/tailwind.js",
    "/static/js/alpine.js",
    "/static/js/dexie.js",
    "/static/js/signature_pad.js", // Ensure this exists in your static/js folder
    "/static/js/html2pdf.bundle.min.js", // <--- ADDED: Critical for saving PDF offline
    "/static/css/input.css",
    "/static/manifest.json",
    "/static/img/icon-192x192.png",
    "/static/img/icon-512x512.png",
    "https://unpkg.com/htmx.org@1.9.10",
    "https://unpkg.com/dexie@latest/dist/dexie.js", // Added for receipt.html
    "https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js",
    "https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js",
    "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap"
];

// Database init remains the same
const db = new Dexie("QuikFlo_Offline");
db.version(4).stores({
    outbox: "++id, type, action, url, data, timestamp",
    inventory_cache: "id, name, sku",
    branches_cache: "id, name",
    customers_cache: "id, name, phone",
    invoices: "id, invoice_number",
    pages: "url, content"
});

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

self.addEventListener("fetch", event => {
    if (event.request.method !== "GET") return;

    const url = new URL(event.request.url);
    const isHtmx = event.request.headers.get("HX-Request") === "true";
    const isNavigation = event.request.mode === "navigate" || isHtmx;

    // Handle Static Assets (Optimized caching)
    if (
        (url.origin === self.location.origin && (url.pathname.includes("/static/") || url.pathname.includes("/uploads/"))) ||
        url.host.includes("fonts.googleapis.com") ||
        url.host.includes("fonts.gstatic.com") ||
        url.host.includes("unpkg.com") || // <--- ADDED: Cache Dexie from unpkg
        url.host.includes("cdnjs.cloudflare.com") // <--- ADDED: Cache QR and PDF libs
    ) {
        event.respondWith(
            caches.match(event.request).then(cached => {
                const fetched = fetch(event.request).then(response => {
                    if (response.ok) caches.open(CACHE_NAME).then(cache => cache.put(event.request, response.clone()));
                    return response;
                }).catch(() => null);
                return cached || fetched;
            })
        );
        return;
    }

    event.respondWith((async () => {
        try {
            const networkResponse = await fetch(event.request, { credentials: "include" });

            if (networkResponse.redirected && networkResponse.url.includes("/login") && isNavigation) {
                return caches.match(OFFLINE_URL);
            }

            if (isHtmx && networkResponse.ok) {
                const text = await networkResponse.clone().text();
                await db.pages.put({ url: event.request.url, content: text });
            }

            return networkResponse;
        } catch (err) {
            // Check cache for the requested URL
            const cachedResponse = await caches.match(event.request);
            if (cachedResponse) return cachedResponse;

            // SPECIAL CASE: Redirect any receipt view request to the offline shell when disconnected
            if (isNavigation && url.pathname.includes("/receipt/")) {
                return caches.match("/invoices/receipt/offline");
            }

            if (isNavigation) {
                const page = await db.pages.get(event.request.url);
                return page ? new Response(page.content, { headers: { "Content-Type": "text/html; charset=utf-8" } }) : caches.match(OFFLINE_URL);
            }

            return new Response("Offline Mode", { status: 503 });
        }
    })());
});

// Process Outbox (Your existing sync logic)
async function processOutbox() {
    const pending = await db.outbox.toArray();
    if (!pending.length) return;
    
    broadcast({ type: "SYNC_START", count: pending.length });
    
    for (const item of pending) {
        try {
            // Optimized endpoint logic
            let endpoint = item.url || (item.type === "invoice" ? "/invoices/add_invoice" : "/customers/add_api");
            
            const res = await fetch(endpoint, {
                method: "POST",
                headers: { 
                    "Content-Type": "application/json", 
                    "X-Requested-With": "XMLHttpRequest" 
                },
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

async function broadcast(msg) {
    const clients = await self.clients.matchAll();
    clients.forEach(client => client.postMessage(msg));
}
