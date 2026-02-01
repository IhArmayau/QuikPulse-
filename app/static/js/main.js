/**
 * QuikFlo Main Frontend Controller
 * Handles Offline-First Logic, Dexie Storage, and UI Feedback
 */

// 1. INITIALIZE DATABASE (Must match sw.js schema and version)
const db = new Dexie("QuikFlo_Offline");
db.version(4).stores({
    outbox: "++id, type, url, data, timestamp",
    products: "id, name, sku, branch_id",
    customers: "id, name",
    branches: "id, name"
});

/**
 * 2. THE TRAFFIC CONTROLLER (Universal)
 * Handles Invoices, Customers, and any other POST data
 */
async function performAction(data, type, targetUrl) {
    if (navigator.onLine) {
        try {
            const response = await fetch(targetUrl, {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: JSON.stringify(data)
            });

            // If session expired (302/401) or Server Error, fallback to offline
            if (!response.ok) throw new Error("Server unavailable");
            
            const result = await response.json();
            return result;
        } catch (err) {
            console.warn(`${type} upload failed, saving to outbox.`);
            return saveToOffline(data, type, targetUrl);
        }
    } else {
        return saveToOffline(data, type, targetUrl);
    }
}

// Shortcut functions for your existing UI calls
const saveInvoice = (invoiceData) => performAction(invoiceData, 'CREATE_INVOICE', '/api/sync');
const saveCustomer = (customerData) => performAction(customerData, 'CREATE_CUSTOMER', '/customers/add_api');

/**
 * 3. UNIFIED OFFLINE STORAGE LOGIC
 */
async function saveToOffline(data, type, url) {
    try {
        await db.outbox.add({
            type: type,
            url: url,
            data: data,
            timestamp: new Date().toISOString()
        });

        updateUIPendingCount();

        if ('serviceWorker' in navigator) {
            const registration = await navigator.serviceWorker.ready;
            // Trigger the sync manager
            if (registration.sync) {
                await registration.sync.register('sync-outbox');
            } else {
                // Manual fallback for older browsers
                navigator.serviceWorker.controller.postMessage({ type: 'FORCE_SYNC' });
            }
        }

        console.log(`📍 ${type} cached locally for URL: ${url}`);
        return { status: 'offline_saved', type: type };
    } catch (err) {
        console.error("Local storage error:", err);
        alert("Device storage issue. Please check your browser settings.");
    }
}

/**
 * 4. UI HELPERS & MESSAGE HANDLING
 */
async function updateUIPendingCount() {
    const alpineRoot = document.querySelector('[x-data]');
    if (alpineRoot && alpineRoot.__x) {
        const count = await db.outbox.count();
        alpineRoot.__x.$data.pendingSyncCount = count;
    }
}

function closeSyncModal() {
    const modal = document.getElementById('sync-success-modal');
    if (modal) modal.classList.add('hidden');
}

// Handle messages from the Service Worker
if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', event => {
        const alpineRoot = document.querySelector('[x-data]');
        if (!alpineRoot || !alpineRoot.__x) return;

        const data = event.data;

        if (data.type === 'SYNC_START') {
            alpineRoot.__x.$data.isSyncing = true;
        }

        if (data.type === 'SYNC_COMPLETED' || data.type === 'SYNC_PARTIAL') {
            alpineRoot.__x.$data.isSyncing = false;
            updateUIPendingCount();
            
            if (data.type === 'SYNC_COMPLETED') {
                const modal = document.getElementById('sync-success-modal');
                if (modal) {
                    modal.classList.remove('hidden');
                    // Auto-refresh dashboard if needed
                    if (window.location.pathname.includes('dashboard')) {
                        setTimeout(() => window.location.reload(), 2000);
                    }
                }
            }
        }
    });
}

// Refresh count on load
document.addEventListener('DOMContentLoaded', updateUIPendingCount);
// Sync when coming back online automatically
window.addEventListener('online', () => {
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.ready.then(reg => {
            reg.active.postMessage({ type: 'FORCE_SYNC' });
        });
    }
});
