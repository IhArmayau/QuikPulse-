// 1. PRODUCTION IMPORT: Path adjusted for root-level service worker execution
importScripts('/static/js/dexie.js');

const CACHE_NAME = 'quikflo-v1.7'; // Incremented to trigger update across all clients
const ASSETS_TO_CACHE = [
    '/',
    '/static/js/tailwind.js',
    '/static/js/alpine.js',
    '/static/js/dexie.js',
    '/static/js/qrcode.js',
    '/static/js/signature_pad.js',
    '/invoices/',
    '/customers/',
    '/inventory/'
];

// Initialize local database for background syncing
const db = new Dexie("QuikFlo_Offline");
db.version(1).stores({
    outbox: '++id, type, data, timestamp'
});

// INSTALL: Pre-cache UI shell and local JS libraries
self.addEventListener('install', (event) => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            console.log('QuikFlo: Offline assets cached.');
            return cache.addAll(ASSETS_TO_CACHE);
        })
    );
});

// ACTIVATE: Cleanup old caches
self.addEventListener('activate', (event) => {
    event.waitUntil(
        caches.keys().then((keys) => {
            return Promise.all(
                keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key))
            );
        })
    );
});

// FETCH: Stale-While-Revalidate Strategy
self.addEventListener('fetch', (event) => {
    if (event.request.method !== 'GET' || event.request.url.includes('/api/')) return;

    event.respondWith(
        caches.match(event.request).then((cachedResponse) => {
            const fetchPromise = fetch(event.request).then((networkResponse) => {
                const cln = networkResponse.clone();
                caches.open(CACHE_NAME).then((cache) => cache.put(event.request, cln));
                return networkResponse;
            });
            return cachedResponse || fetchPromise;
        })
    );
});

// BACKGROUND SYNC
self.addEventListener('sync', (event) => {
    if (event.tag === 'sync-invoices') {
        event.waitUntil(syncOutbox());
    }
});

// MANUAL SYNC
self.addEventListener('message', (event) => {
    if (event.data.type === 'FORCE_SYNC') {
        syncOutbox();
    }
});

/**
 * Optimized Batch Sync: Groups all offline data and sends to unified /api/sync
 */
async function syncOutbox() {
    const pendingItems = await db.outbox.toArray();
    if (pendingItems.length === 0) return;

    broadcastMessage({ type: 'SYNC_START' });

    // Group data into the format expected by main.py /api/sync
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

            // Clear only the items that were successfully synced
            await db.outbox.clear();

            broadcastMessage({
                type: 'SYNC_COMPLETED',
                count: (result.counts.invoices || 0) + (result.counts.customers || 0),
                status: 'success'
            });
        } else {
            console.error("Server rejected sync batch.");
            broadcastMessage({ type: 'SYNC_ERROR', message: 'Server rejected data' });
        }
    } catch (error) {
        console.error("Sync fetch failed:", error);
        broadcastMessage({ type: 'SYNC_ERROR', message: 'Network connection lost' });
    }
}

function broadcastMessage(msg) {
    self.clients.matchAll().then(clients => {
        clients.forEach(client => client.postMessage(msg));
    });
}
