<!DOCTYPE html>
<html lang="en" x-data="{
    darkMode: localStorage.getItem('dark') === 'true',
    isOnline: navigator.onLine,
    isSyncing: false,
    pendingSyncCount: 0,
    sidebarOpen: false,
    searchQuery: ''
}" :class="{ 'dark': darkMode }" @online.window="isOnline = true" @offline.window="isOnline = false" x-init="updatePendingCount()">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ app_name }} | Command Center</title>

    <script src="https://unpkg.com/htmx.org@1.9.10"></script>

    <meta name="theme-color" content="#4f46e5">
    <link rel="manifest" href="{{ url_for('static', filename='manifest.json') }}">
    <link rel="apple-touch-icon" href="{{ url_for('static', filename='img/icon-192x192.png') }}">
    <meta name="apple-mobile-web-app-status-bar" content="#4f46e5">
    <script src="{{ url_for('static', filename='js/tailwind.js') }}"></script>
    <script>
        tailwind.config = {
            darkMode: 'class',
            theme: {
                extend: {
                    fontFamily: {
                        sans: ['Plus Jakarta Sans', 'sans-serif'],
                    }
                }
            }
        }
    </script>
    <script defer src="{{ url_for('static', filename='js/alpine.js') }}"></script>
    <script src="{{ url_for('static', filename='js/dexie.js') }}"></script>
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
        [x-cloak] { display: none !important; }
        body { background-color: #fafbfc; font-family: 'Plus Jakarta Sans', sans-serif; color: #1e293b; opacity: 0; transition: opacity 0.4s ease-in, background-color 0.3s ease; }
        body.loaded { opacity: 1; }
        .dark body { background-color: #0f172a; color: #f1f5f9; }

        /* SPA Progress Bar */
        #spa-progress { position: fixed; top: 0; left: 0; width: 0%; height: 3px; background: #6366f1; z-index: 2000; transition: width 0.3s ease; }

        .stats-card { background-color: #ffffff; border: 1px solid #f1f5f9; border-radius: 1.5rem; padding: 1.5rem; transition: all 0.3s ease; }
        .dark .stats-card { background-color: #1e293b; border-color: #334155; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.2); }

        .nav-link { display: flex; align-items: center; gap: 0.75rem; padding: 0.85rem 1rem; border-radius: 1rem; font-size: 0.875rem; font-weight: 700; color: #64748b; transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1); cursor: pointer; }
        .nav-link:hover { background-color: #f1f5f9; color: #4f46e5; }
        .dark .nav-link:hover { background-color: #1e293b; color: #818cf8; }
        .nav-link.active { background-color: #4f46e5; color: #ffffff; box-shadow: 0 10px 15px -3px rgba(79, 70, 229, 0.4); }
        .nav-link.locked { opacity: 0.5; cursor: not-allowed; pointer-events: none; filter: grayscale(1); }

        .custom-scrollbar::-webkit-scrollbar { width: 4px; }
        .custom-scrollbar::-webkit-scrollbar-thumb { background: #e2e8f0; border-radius: 10px; }
        .dark .custom-scrollbar::-webkit-scrollbar-thumb { background: #334155; }

        @keyframes slideIn { from { transform: translateY(-20px); opacity: 0; } to { transform: translateY(0); opacity: 1; } }
        .flash-msg { animation: slideIn 0.4s ease-out forwards; transition: all 0.5s ease; }
    </style>
</head>
<body class="antialiased"
      onload="document.body.classList.add('loaded')"
      hx-boost="true"
      hx-target="#main-content"
      hx-select="#main-content">

    <div id="spa-progress"></div>

    {% if session.get('impersonator_id') %}
    <div class="bg-indigo-900 text-white py-3 px-4 flex items-center justify-between sticky top-0 z-[200] border-b border-indigo-700 shadow-lg">
        <div class="flex items-center gap-3">
            <div class="relative flex h-3 w-3">
                <span class="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                <span class="relative inline-flex rounded-full h-3 w-3 bg-red-500"></span>
            </div>
            <div>
                <p class="text-[10px] font-black uppercase tracking-widest opacity-70 leading-none mb-1">Impersonation Active</p>
                <p class="text-xs font-black italic tracking-tighter">QUIKFLO FOUNDER</p>
            </div>
        </div>
        <a href="{{ url_for('admin_bp.stop_impersonating') }}" hx-boost="false" class="bg-rose-600 hover:bg-rose-700 text-white px-4 py-2 rounded-xl text-[10px] font-black uppercase tracking-tighter transition-all shadow-lg active:scale-95">
            Exit to Founder Ops
        </a>
    </div>
    {% endif %}

    <div x-show="sidebarOpen" 
         x-transition:enter="transition ease-out duration-300" 
         x-transition:enter-start="opacity-0" 
         x-transition:enter-end="opacity-100" 
         x-transition:leave="transition ease-in duration-200" 
         x-transition:leave-start="opacity-100" 
         x-transition:leave-end="opacity-0" 
         @click="sidebarOpen = false" 
         class="fixed inset-0 bg-slate-900/50 backdrop-blur-sm z-[90] md:hidden" x-cloak></div>

    <div id="sync-success-modal" x-cloak class="hidden fixed inset-0 z-[10000] flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm">
        <div class="bg-white dark:bg-slate-800 rounded-[2.5rem] p-8 max-w-sm w-full shadow-2xl border border-transparent dark:border-slate-700">
            <div class="flex flex-col items-center text-center">
                <div class="w-16 h-16 bg-emerald-100 dark:bg-emerald-900/30 text-emerald-600 dark:text-emerald-400 rounded-full flex items-center justify-center mb-6">
                    <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>
                </div>
                <h3 class="text-xl font-black text-slate-900 dark:text-white uppercase tracking-tighter mb-2">Sync Complete</h3>
                <p class="text-slate-500 dark:text-slate-400 text-xs mb-6 px-4">Your offline transactions were successfully uploaded to the cloud.</p>
                <div class="w-full bg-slate-50 dark:bg-slate-900/50 rounded-2xl p-4 mb-6 border border-slate-100 dark:border-slate-800">
                    <div class="flex justify-between">
                        <span class="text-[9px] font-bold text-slate-400 uppercase">Items Synced</span>
                        <span id="sync-stat-count" class="text-xs font-black text-slate-900 dark:text-white">0</span>
                    </div>
                </div>
                <button onclick="closeSyncModal()" class="w-full py-4 bg-indigo-600 text-white rounded-2xl font-black uppercase tracking-widest text-[10px] hover:bg-indigo-700 transition-colors">Dismiss</button>
            </div>
        </div>
    </div>

    <div x-show="!isOnline" x-cloak class="bg-rose-600 text-white py-2 px-4 text-center font-black uppercase text-[10px] tracking-[0.2em] sticky top-0 z-[110] animate-pulse">
        Offline Mode Active: Changes will sync when network returns
    </div>

    <div id="flash-container" class="fixed top-5 right-5 z-[200] flex flex-col gap-3 pointer-events-none">
        {% with messages = get_flashed_messages(with_categories=true) %}
            {% if messages %}
                {% for category, message in messages %}
                <div class="flash-msg pointer-events-auto bg-white dark:bg-slate-800 border-l-4 {{ 'border-emerald-500' if category == 'success' else 'border-rose-500' }} shadow-2xl rounded-xl p-4 min-w-[300px] flex items-center gap-3 border-y border-r border-transparent dark:border-slate-700">
                    <div class="flex-1">
                        <p class="text-[10px] font-black uppercase text-slate-400 tracking-widest">{{ category }}</p>
                        <p class="text-sm font-bold text-slate-800 dark:text-slate-100">{{ message }}</p>
                    </div>
                    <button onclick="this.parentElement.remove()" class="text-slate-300 hover:text-rose-500 transition-colors">✕</button>
                </div>
                {% endfor %}
            {% endif %}
        {% endwith %}
    </div>

    {% set is_public = (request.endpoint == 'tracking_bp.public_track' or request.endpoint == 'invoices_bp.public_receipt') %}
    {% set show_sidebar = (current_user.is_authenticated and not is_public) %}

    {% if current_user.is_authenticated %}
        {% set user_role = current_user.role | lower %}
        {% set name_check = current_user.username | upper %}
        {% if name_check == 'FOUNDER' %}
            {% set is_founder = true %}
            {% set is_admin = true %}
            {% set sub_active = true %}
        {% else %}
            {% set is_founder = (user_role == 'founder' or current_user.is_founder or session.get('impersonator_id')) %}
            {% set is_admin = (user_role == 'admin' or is_founder) %}
            {% set sub_active = (current_user.subscription_active or is_founder) %}
        {% endif %}
    {% else %}
        {% set sub_active = false %}
        {% set is_founder = false %}
        {% set is_admin = false %}
    {% endif %}

    {% if show_sidebar %}
    <header class="md:hidden bg-white dark:bg-slate-900 border-b border-slate-100 dark:border-slate-800 p-4 sticky top-0 z-[60] flex items-center">
        <button @click.stop="sidebarOpen = true" class="p-2 mr-4 bg-slate-50 dark:bg-slate-800 rounded-xl">
            <svg class="w-6 h-6 dark:text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16" stroke-width="2" stroke-linecap="round"/></svg>
        </button>
        <span class="font-bold text-slate-900 dark:text-white">{{ app_name }}</span>
    </header>

    <aside id="main-sidebar" x-cloak :class="sidebarOpen ? 'translate-x-0' : '-translate-x-full'" class="fixed inset-y-0 left-0 z-[100] w-72 bg-white dark:bg-slate-900 border-r border-slate-100 dark:border-slate-800 transform md:translate-x-0 transition-transform duration-300 shadow-2xl md:shadow-none">
        <div class="h-full flex flex-col p-6 overflow-hidden">
            <div class="flex items-center gap-3 mb-6 px-2">
                <div class="w-11 h-11 bg-indigo-600 rounded-2xl flex items-center justify-center text-white font-black shadow-lg">
                    {{ app_name[0] | upper }}
                </div>
                <div class="flex flex-col">
                    <span class="text-xl font-black tracking-tighter text-slate-900 dark:text-white truncate max-w-[150px]">{{ app_name }}</span>
                    <span class="text-[9px] font-black text-indigo-500 uppercase tracking-widest mt-1">SaaS Management</span>
                </div>
                <button @click="sidebarOpen = false" class="md:hidden ml-auto p-2 text-slate-400">✕</button>
            </div>

            <div class="px-2 mb-6">
                <div class="relative group">
                    <div class="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400 group-focus-within:text-indigo-500 transition-colors">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2.5" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/></svg>
                    </div>
                    <input type="text" x-model="searchQuery" placeholder="Search operations..." class="w-full pl-10 pr-4 py-2.5 bg-slate-50 dark:bg-slate-800/50 border border-slate-100 dark:border-slate-800 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20 focus:border-indigo-500 transition-all">
                </div>
            </div>

            <nav class="flex-1 space-y-1 overflow-y-auto custom-scrollbar pr-1">
                {% if is_founder %}
                <div class="pb-4" x-show="!searchQuery || 'founder admin access dashboard'.includes(searchQuery.toLowerCase())">
                    <p class="text-[10px] font-black text-indigo-500 uppercase tracking-widest mb-3 px-2">Founder Access</p>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'founder admin dashboard'.includes(searchQuery.toLowerCase())" href="{{ url_for('admin_bp.founder_dashboard') }}" class="nav-link {{ 'active' if active_page == 'admin_bp.founder_dashboard' }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"/></svg>
                        Global Command
                    </a>
                </div>
                {% endif %}

                <div x-show="!searchQuery || 'control tower fleet command dispatch queue analytics intel'.includes(searchQuery.toLowerCase())">
                    <p class="text-[10px] font-black text-slate-400 uppercase tracking-widest mb-3 px-2">Operations</p>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'control tower'.includes(searchQuery.toLowerCase())" href="{{ url_for('main_bp.dashboard') }}" class="nav-link {{ 'active' if active_page == 'main_bp.dashboard' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"/></svg>
                        Control Tower {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'fleet command'.includes(searchQuery.toLowerCase())" href="{{ url_for('tracking_bp.tracking') }}" class="nav-link {{ 'active' if active_page == 'tracking_bp.tracking' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 11a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
                        Fleet Command {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'dispatch queue'.includes(searchQuery.toLowerCase())" href="{{ url_for('deliveries_bp.deliveries') }}" class="nav-link {{ 'active' if active_page == 'deliveries_bp.deliveries' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 17a2 2 0 11-4 0 2 2 0 014 0zM19 17a2 2 0 11-4 0 2 2 0 014 0z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16V6a1 1 0 00-1-1H4a1 1 0 00-1 1v10a1 1 0 001 1h1m8-1a1 1 0 01-1 1H9m4-1V8a1 1 0 011-1h2.586a1 1 0 01.707.293l3.414 3.414a1 1 0 01.293.707V16a1 1 0 01-1 1h-1m-6-1a1 1 0 001 1h1m-4 0h4"/></svg>
                        Dispatch Queue {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'analytics intel'.includes(searchQuery.toLowerCase())" href="{{ url_for('analytics_bp.dashboard') }}" class="nav-link {{ 'active' if active_page == 'analytics_bp.dashboard' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/></svg>
                        Operations Intel {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                </div>

                <div class="py-2" x-show="!searchQuery || 'billing ledger crm directory history archive'.includes(searchQuery.toLowerCase())">
                    <p class="text-[10px] font-black text-slate-400 uppercase tracking-widest mb-3 px-2">Commercial</p>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'billing ledger'.includes(searchQuery.toLowerCase())" href="{{ url_for('invoices_bp.invoices') }}" class="nav-link {{ 'active' if active_page == 'invoices_bp.invoices' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
                        Billing Ledger {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'crm directory'.includes(searchQuery.toLowerCase())" href="{{ url_for('customers_bp.customers') }}" class="nav-link {{ 'active' if active_page == 'customers_bp.customers' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"/></svg>
                        CRM Directory {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'history archive'.includes(searchQuery.toLowerCase())" href="{{ url_for('deliveries_bp.history') }}" class="nav-link {{ 'active' if active_page == 'deliveries_bp.history' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
                        Audit Archive {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                </div>

                <div class="py-2" x-show="!searchQuery || 'stock control branches nodes'.includes(searchQuery.toLowerCase())">
                    <p class="text-[10px] font-black text-slate-400 uppercase tracking-widest mb-3 px-2">Infrastructure</p>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'stock control'.includes(searchQuery.toLowerCase())" href="{{ url_for('inventory_bp.list_inventory') }}" class="nav-link {{ 'active' if active_page == 'inventory_bp.list_inventory' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"/></svg>
                        Stock Control {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'branches nodes'.includes(searchQuery.toLowerCase())" href="{{ url_for('branches_bp.list_branches') }}" class="nav-link {{ 'active' if active_page == 'branches_bp.list_branches' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2-2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"/></svg>
                        Store Outlets {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                </div>

                <div class="py-2" x-show="!searchQuery || 'staff access subscription business settings my profile'.includes(searchQuery.toLowerCase())">
                    <p class="text-[10px] font-black text-slate-400 uppercase tracking-widest mb-3 px-2">Administration</p>
                    {% if is_admin %}
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'staff access'.includes(searchQuery.toLowerCase())" href="{{ url_for('users_bp.list_users') }}" class="nav-link {{ 'active' if active_page == 'users_bp.list_users' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 7a2 2 0 012 2m4 0a6 6 0 01-7.743 5.743L11 17H9v2H7v2H4a1 1 0 01-1-1v-2.586a1 1 0 01.293-.707l5.964-5.964A6 6 0 1121 9z"/></svg>
                        Staff Access {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'subscription'.includes(searchQuery.toLowerCase())" href="{{ url_for('main_bp.billing') }}" class="nav-link {{ 'active' if active_page == 'main_bp.billing' }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 10h18M7 15h1m4 0h1m-7 4h12a2 2 0 002-2V5a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z"/></svg>
                        Subscription
                    </a>
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'business settings'.includes(searchQuery.toLowerCase())" href="{{ url_for('main_bp.settings') }}" class="nav-link {{ 'active' if active_page == 'main_bp.settings' }} {{ 'locked' if not sub_active }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z"/><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/></svg>
                        Business Settings {% if not sub_active %}<span class="ml-auto text-xs">🔒</span>{% endif %}
                    </a>
                    {% endif %}
                    <a @click="sidebarOpen = false" x-show="!searchQuery || 'my profile'.includes(searchQuery.toLowerCase())" href="{{ url_for('main_bp.profile') }}" class="nav-link {{ 'active' if active_page == 'my_bp.profile' }}">
                        <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" /></svg>
                        My Profile
                    </a>
                </div>

                <div x-show="pendingSyncCount > 0" class="mt-4 px-2">
                    <button @click="triggerManualSync()" class="w-full flex items-center justify-between bg-indigo-50 dark:bg-indigo-900/20 border border-indigo-100 dark:border-indigo-800/50 p-3 rounded-xl hover:bg-indigo-100 dark:hover:bg-indigo-900/40 transition-all">
                        <div class="flex items-center gap-2">
                            <svg :class="isSyncing ? 'animate-spin' : ''" class="w-4 h-4 text-indigo-600 dark:text-indigo-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
                            <span class="text-[10px] font-black text-indigo-700 dark:text-indigo-300 uppercase">Sync Pending</span>
                        </div>
                        <span x-text="pendingSyncCount" class="bg-indigo-600 text-white text-[9px] px-2 py-0.5 rounded-full"></span>
                    </button>
                </div>
            </nav>

            <div class="mt-auto pt-6 border-t border-slate-100 dark:border-slate-800">
                {% if not sub_active %}
                <div class="mb-4 p-3 bg-rose-50 dark:bg-rose-900/20 rounded-2xl border border-rose-100 dark:border-rose-900/30">
                    <p class="text-[9px] font-black text-rose-600 dark:text-rose-400 uppercase mb-1">Service Expired</p>
                    <p class="text-[8px] font-bold text-rose-400 dark:text-rose-500 leading-tight">Your access is restricted. Renew subscription to resume operations.</p>
                </div>
                {% endif %}

                <div class="flex items-center gap-3 p-2 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-100 dark:border-slate-800">
                    <div class="shrink-0 w-9 h-9 bg-indigo-600 text-white rounded-xl flex items-center justify-center relative shadow-sm">
                        <svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" /></svg>
                        <div :class="isOnline ? (isSyncing ? 'bg-amber-500 animate-ping' : 'bg-emerald-500') : 'bg-rose-500'" class="absolute -bottom-1 -right-1 w-3 h-3 border-2 border-white dark:border-slate-800 rounded-full"></div>
                    </div>
                    <div class="flex-1 min-w-0">
                        <p class="text-[10px] font-black text-slate-900 dark:text-white truncate uppercase">{{ current_user.username }}</p>
                        <p class="text-[8px] font-bold text-slate-400 uppercase tracking-tighter" x-text="isOnline ? (isSyncing ? 'Syncing...' : 'Network Live') : 'Offline'"></p>
                    </div>
                    <div class="flex items-center gap-1">
                        <button @click="darkMode = !darkMode; localStorage.setItem('dark', darkMode)" class="p-1.5 text-slate-400 hover:text-indigo-500 transition-colors">
                            <svg x-show="!darkMode" class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-width="2.5" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"/></svg>
                            <svg x-show="darkMode" x-cloak class="w-4 h-4 text-amber-400" fill="currentColor" viewBox="0 0 20 20"><path d="M10 2a1 1 0 011 1v1a1 1 0 11-2 0V3a1 1 0 011-1z"/></svg>
                        </button>
                        <a href="{{ url_for('auth_bp.logout') }}" hx-boost="false" class="p-1.5 text-rose-400 hover:text-rose-600"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M17 16l4-4m4 4H7" stroke-width="2.5" stroke-linecap="round"/></svg></a>
                    </div>
                </div>
            </div>
        </div>
    </aside>
    {% endif %}

    <main id="main-content" class="{{ 'md:ml-72' if show_sidebar else '' }} min-h-screen flex flex-col">
        <div class="flex-grow max-w-7xl mx-auto p-4 md:p-10 w-full">
            {% block content %}{% endblock %}
        </div>
        {% include 'includes/_footer.html' %}
    </main>

    <script>
        // --- SPA LOADING & UI MANAGEMENT ---
        document.addEventListener("htmx:beforeRequest", () => { 
            document.getElementById('spa-progress').style.width = '30%'; 
        });

        document.addEventListener("htmx:afterOnLoad", () => {
            // Complete Progress Bar
            document.getElementById('spa-progress').style.width = '100%';
            setTimeout(() => { document.getElementById('spa-progress').style.width = '0%'; }, 200);
            
            // GLOBAL FALLBACK: Ensure Alpine State is false after any load
            const root = document.querySelector('[x-data]');
            if(window.Alpine && root) {
                Alpine.$data(root).sidebarOpen = false;
            }

            initAlertDismissal();
        });

        function initAlertDismissal() {
            const alerts = document.querySelectorAll('.flash-msg');
            alerts.forEach(alert => {
                setTimeout(() => {
                    if(alert) {
                        alert.style.opacity = '0';
                        alert.style.transform = 'translateY(-20px)';
                        setTimeout(() => alert.remove(), 500);
                    }
                }, 4000);
            });
        }
        document.addEventListener('DOMContentLoaded', initAlertDismissal);

        // --- PRODUCTION UNIFIED OFFLINE BRAIN ---
        const db = new Dexie("QuikFlo_Offline");
        db.version(3).stores({
            outbox: '++id, type, url, data, timestamp',
            inventory_cache: 'id, name, sku',
            branches_cache: 'id, name',
            customers_cache: 'id, name, phone'
        });

        const SyncManager = {
            pushLocalDataToServer: async function() {
                if (!navigator.onLine) return;
                const root = document.querySelector('[x-data]');
                const alpineData = root ? Alpine.$data(root) : null;
                const pendingItems = await db.outbox.toArray();

                if (pendingItems.length === 0) {
                    if (alpineData) alpineData.isSyncing = false;
                    return;
                }

                if (alpineData) alpineData.isSyncing = true;
                try {
                    for (const item of pendingItems) {
                        let endpoint = item.url || "";
                        if (!endpoint) {
                            switch(item.type) {
                                case 'invoice':  endpoint = "/invoices/create_api"; break;
                                case 'customer': endpoint = "/customers/add_api"; break;
                                case 'inventory_add': endpoint = "/inventory/add"; break;
                                case 'branch_update': endpoint = "/branches/update_api"; break;
                                case 'branch_add': endpoint = "/branches/add"; break;
                                case 'inventory_transfer': endpoint = "/inventory/transfer_stock"; break;
                                case 'staff_onboard': endpoint = "/users/add_api"; break;
                                default: endpoint = "/api/sync";
                            }
                        }

                        const response = await fetch(endpoint, {
                            method: 'POST',
                            headers: {
                                'Content-Type': 'application/json',
                                'X-Requested-With': 'XMLHttpRequest'
                            },
                            body: JSON.stringify(item.data)
                        });

                        if (response.ok) {
                            await db.outbox.delete(item.id);
                        } else {
                            console.error(`Sync failed for ${item.type}:`, await response.text());
                        }
                    }

                    if (alpineData) {
                        alpineData.isSyncing = false;
                        updatePendingCount();
                        const finalCount = await db.outbox.count();
                        if (finalCount === 0) showSyncSuccess(pendingItems.length);
                    }

                    SyncManager.refreshCaches();
                    if (window.location.pathname.includes('/inventory/list')) {
                        htmx.ajax('GET', window.location.pathname, '#main-content');
                    }
                } catch (err) {
                    console.error("Sync failed:", err);
                    if (alpineData) alpineData.isSyncing = false;
                }
            },
            refreshCaches: async function() {
                if (!navigator.onLine) return;
                try {
                    const [inv, br] = await Promise.all([
                        fetch('/inventory/api/list').then(r => r.ok ? r.json() : null),
                        fetch('/branches/api/list').then(r => r.ok ? r.json() : null)
                    ]);
                    if (inv) {
                        await db.inventory_cache.clear();
                        await db.inventory_cache.bulkAdd(inv.products || inv);
                    }
                    if (br) {
                        await db.branches_cache.clear();
                        await db.branches_cache.bulkAdd(br.branches || br);
                    }
                } catch (e) { console.warn("Cache refresh failed"); }
            }
        };

        async function updatePendingCount() {
            const count = await db.outbox.count();
            const root = document.querySelector('[x-data]');
            if(window.Alpine && root) {
                const alpineData = Alpine.$data(root);
                if(alpineData) {
                    alpineData.pendingSyncCount = count;
                    alpineData.isOnline = navigator.onLine;
                }
            }
        }

        async function triggerManualSync() {
            if (!navigator.onLine) return;
            await SyncManager.pushLocalDataToServer();
        }

        function showSyncSuccess(count) {
            const modal = document.getElementById('sync-success-modal');
            const countSpan = document.getElementById('sync-stat-count');
            if(countSpan) countSpan.innerText = count;
            if(modal) modal.classList.remove('hidden');
        }

        function closeSyncModal() {
            const modal = document.getElementById('sync-success-modal');
            if(modal) modal.classList.add('hidden');
        }

        if ('serviceWorker' in navigator) {
            window.addEventListener('load', () => {
                navigator.serviceWorker.register("{{ url_for('static', filename='js/sw.js') }}").then(reg => {
                    navigator.serviceWorker.addEventListener('message', event => {
                        const root = document.querySelector('[x-data]');
                        const alpineData = root ? Alpine.$data(root) : null;
                        if (event.data.type === 'SYNC_START' && alpineData) alpineData.isSyncing = true;
                        if (event.data.type === 'SYNC_COMPLETED' && alpineData) {
                            alpineData.isSyncing = false;
                            updatePendingCount();
                            showSyncSuccess(event.data.count || 0);
                        }
                    });
                });
            });
        }

        window.addEventListener('online', SyncManager.pushLocalDataToServer);
        window.addEventListener('load', () => {
            updatePendingCount();
            SyncManager.pushLocalDataToServer();
            SyncManager.refreshCaches();
        });
        setInterval(updatePendingCount, 3000);
    </script>
</body>
</html>
