// 1. INITIALIZE DATABASE
const db = new Dexie("QuikFlo_Offline");
db.version(1).stores({
    outbox: '++id, type, data, timestamp'
});

/**
 * 2. THE TRAFFIC CONTROLLER (Invoices)
 */
async function saveInvoice(invoiceData) {
    if (navigator.onLine) {
        try {
            const response = await fetch("/invoices/create_api", {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(invoiceData)
            });
            if (!response.ok) throw new Error("Server Error");
            return await response.json();
        } catch (err) {
            console.warn("Invoice upload failed, saving offline.");
            return saveToOffline(invoiceData, 'CREATE_INVOICE');
        }
    } else {
        return saveToOffline(invoiceData, 'CREATE_INVOICE');
    }
}

/**
 * 3. NEW: THE TRAFFIC CONTROLLER (Customers)
 */
async function saveCustomer(customerData) {
    if (navigator.onLine) {
        try {
            const response = await fetch("/customers/add_api", {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(customerData)
            });
            if (!response.ok) throw new Error("Server Error");
            return await response.json();
        } catch (err) {
            console.warn("Customer upload failed, saving offline.");
            return saveToOffline(customerData, 'CREATE_CUSTOMER');
        }
    } else {
        return saveToOffline(customerData, 'CREATE_CUSTOMER');
    }
}

/**
 * 4. UNIFIED OFFLINE STORAGE LOGIC
 */
async function saveToOffline(data, type) {
    try {
        await db.outbox.add({
            type: type, // 'CREATE_INVOICE' or 'CREATE_CUSTOMER'
            data: data,
            timestamp: new Date().toISOString()
        });

        updateUIPendingCount();

        if ('serviceWorker' in navigator) {
            const registration = await navigator.serviceWorker.ready;
            if ('sync' in registration) {
                // We use the same sync tag; the SW is now smart enough to handle both
                await registration.sync.register('sync-invoices');
            }
        }

        console.log(`📍 ${type} saved locally.`);
        return { status: 'offline_saved', type: type };
    } catch (err) {
        console.error("Local storage error:", err);
        alert("Device storage full. Could not save data.");
    }
}

/**
 * 5. UI HELPERS & MESSAGE HANDLING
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

if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.addEventListener('message', event => {
            const alpineRoot = document.querySelector('[x-data]');
            if (!alpineRoot || !alpineRoot.__x) return;

            const data = event.data;

            if (data.type === 'SYNC_START') {
                alpineRoot.__x.$data.isSyncing = true;
            }

            if (data.type === 'SYNC_COMPLETED') {
                alpineRoot.__x.$data.isSyncing = false;
                updateUIPendingCount();

                const modal = document.getElementById('sync-success-modal');
                const statCount = document.getElementById('sync-stat-count');
                const statValue = document.getElementById('sync-stat-value');

                if (modal && statCount) {
                    // This now shows how many SALES were synced
                    statCount.innerText = data.count || 0;
                    if (statValue && data.total) {
                        statValue.innerText = `₦${data.total.toLocaleString()}`;
                    }
                    modal.classList.remove('hidden');
                }
            }
        });
    });
}

document.addEventListener('DOMContentLoaded', updateUIPendingCount);
