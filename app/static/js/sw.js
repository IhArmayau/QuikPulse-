// 1. PRODUCTION IMPORT
importScripts('/static/js/dexie.js');

// Incrementing to v1.8 to force browser to update the Service Worker
const CACHE_NAME = 'quikflo-v1.8'; 
const ASSETS_TO_CACHE = [
    '/', 
    '/static/js/tailwind.js',
    '/static/js/alpine.js',
    '/static/js/dexie.js',
    '/static/js/qrcode.js',
    '/static/js/signature_pad.js',
    '/static/manifest.json',
    '/invoices/',
    '/customers/',
    '/inventory/'
];

// Initialize local database for background syncing
const db = new Dexie("QuikFlo_Offline");
db.version(1).stores({
    outbox: '++id, type, data, timestamp'
});

// INSTALL: Pre-cache UI shell
self.addEventListener('install', (event) => {
    self.skipWaiting();
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => {
            console.log('QuikFlo: Pre-caching critical assets');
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

// FETCH: Network-First with Offline Fallback
self.addEventListener('fetch', (event) => {
    // Skip non-GET requests and API calls (handled by Dexie/Background Sync)
    if (event.request.method !== 'GET' || event.request.url.includes('/api/')) return;

    event.respondWith(
        fetch(event.request)
            .then((networkResponse) => {
                // If network is online, update the cache with the new version
                const cln = networkResponse.clone();
                caches.open(CACHE_NAME).then((cache) => cache.put(event.request, cln));
                return networkResponse;
            })
            .catch(() => {
                // IF OFFLINE: Try to find the page in cache
                return caches.match(event.request).then((cachedResponse) => {
                    // Return cached page OR fallback to the main dashboard root '/'
                    return cachedResponse || caches.match('/');
                });
            })
    );
});

// BACKGROUND SYNC
self.addEventListener('sync', (event) => {
    if (event.tag === 'sync-invoices') {
        event.waitUntil(syncOutbox());
    }
});

// MANUAL SYNC (via Alpine.js/UI)
self.addEventListener('message', (event) => {
    if (event.data.type === 'FORCE_SYNC') {
        syncOutbox();
    }
});

/**
 * Optimized Batch Sync Logic
 */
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
                count: (result.counts.invoices || 0) + (result.counts.customers || 0),
                status: 'success'
            });
        }
    } catch (error) {
        console.error("Sync failed:", error);
        broadcastMessage({ type: 'SYNC_ERROR', message: 'Network connection lost' });
    }
}

function broadcastMessage(msg) {
    self.clients.matchAll().then(clients => {
        clients.forEach(client => client.postMessage(msg));
    });
}
