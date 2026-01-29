// 1. PRODUCTION IMPORT
importScripts('/static/js/dexie.js');

// Incrementing to v1.9 to force browser update
const CACHE_NAME = 'quikflo-v1.9';
const ASSETS_TO_CACHE = [
    '/',
    '/static/js/tailwind.js',
    '/static/js/alpine.js',
    '/static/js/dexie.js',
    '/static/js/qrcode.js',
    '/static/js/signature_pad.js',
    '/static/manifest.json'
];

// Initialize local database
const db = new Dexie("QuikFlo_Offline");
db.version(1).stores({
    outbox: '++id, type, data, timestamp'
});

// INSTALL: Pre-cache UI shell
self.addEventListener('install', (event) => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS_TO_CACHE))
    );
});

// ACTIVATE: Cleanup old caches
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) => Promise.all(
            keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))
        ))
    );
});

// FETCH: Network-First with Offline Fallback
self.addEventListener('fetch', (event) => {
    // Skip non-GET and API calls
    if (event.request.method !== 'GET' || event.request.url.includes('/api/')) return;

    event.respondWith(
        fetch(event.request)
            .then((networkResponse) => {
                const cln = networkResponse.clone();
                caches.open(CACHE_NAME).then((cache) => cache.put(event.request, cln));
                return networkResponse;
            })
            .catch(() => {
                // IF OFFLINE: Try cache, fallback to root dashboard
                return caches.match(event.request).then((cachedResponse) => {
                    return cachedResponse || caches.match('/');
                });
            })
    );
});

// BACKGROUND SYNC
self.addEventListener('sync', (event) => {
    if (event.tag === 'sync-invoices') event.waitUntil(syncOutbox());
});

// MANUAL SYNC
self.addEventListener('message', (event) => {
    if (event.data.type === 'FORCE_SYNC') syncOutbox();
});

async function syncOutbox() {
    const pendingItems = await db.outbox.toArray();
    if (pendingItems.length === 0) return;

    broadcastMessage({ type: 'SYNC_START' });

    const syncPayload = {
        customers: pendingItems.filter(i => i.type === 'CREATE_CUSTOMER').map(i => i.data),
        invoices: pendingItems.filter(i => i.type === 'CREATE_INVOICE').map(i => i.data)
    };

    try {
        const response = await fetch('/api/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(syncPayload)
        });

        if (response.ok) {
            const result = await response.json();
            await db.outbox.clear();
            broadcastMessage({
                type: 'SYNC_COMPLETED',
                count: (result.counts.invoices || 0) + (result.counts.customers || 0)
            });
        }
    } catch (error) {
        broadcastMessage({ type: 'SYNC_ERROR' });
    }
}

function broadcastMessage(msg) {
    self.clients.matchAll().then(clients => {
        clients.forEach(client => client.postMessage(msg));
    });
}
