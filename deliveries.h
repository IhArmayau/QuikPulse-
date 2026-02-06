~/.../templates/pages $ cat deliveries.html                            {% extends "base.html" %}
{% block content %}
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"/>                                                              <link rel="stylesheet" href="https://unpkg.com/leaflet-routing-machine@3.2.12/dist/leaflet-routing-machine.css" />                            <script src="https://cdn.jsdelivr.net/npm/sweetalert2@11"></script>
                                                                       <style>
    :root {                                                                    --glass-bg: rgba(255, 255, 255, 0.9);
        --indigo-primary: #6366f1;                                             --slate-dark: #0f172a;                                                 --emerald-primary: #10b981;                                        }                                                                                                                                             /* 1. MAP & MARKER STYLING */                                          .map-label {                                                               background: var(--glass-bg);
        backdrop-filter: blur(8px);
        padding: 6px 14px;
        border-radius: 12px;
        font-size: 10px;
        font-weight: 800;                                                      color: var(--slate-dark);                                              text-transform: uppercase;                                             display: flex;                                                         align-items: center;                                                   gap: 6px;
        box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.1);                       white-space: nowrap;
        border: 1px solid rgba(255, 255, 255, 0.5);                            z-index: 1000;
    }                                                                      .label-pilot { border-bottom: 3px solid #f59e0b; }
    .label-client { border-bottom: 3px solid var(--indigo-primary); }  
    #map {
        background: #f1f5f9;                                                   border-radius: 2rem;                                                   box-shadow: inset 0 2px 4px 0 rgba(0, 0, 0, 0.05);
        z-index: 10;                                                       }                                                                  
    /* 2. ANIMATIONS */                                                    @keyframes pulse-ring {
        0% { transform: scale(.33); opacity: 1; }                              80%, 100% { opacity: 0; }
    }
    .truck-node-container { position: relative; }
    .truck-node-dot { width: 14px; height: 14px; border-radius: 50%; border: 2px solid white; box-shadow: 0 0 10px rgba(0,0,0,0.2); }
    .truck-node-pulse { position: absolute; top: -13px; left: -13px; width: 40px; height: 40px; border-radius: 50%; animation: pulse-ring 2s infinite; }                                                             
    /* 3. RESPONSIVE DATA CARDS */
    @media (max-width: 1024px) {                                               .responsive-table thead { display: none; }
        .responsive-table tbody {                                                  display: grid;
            grid-template-columns: 1fr;                                            gap: 1.25rem;                                                          padding: 1rem 0;
        }                                                                      .delivery-row {                                                            background: white !important;
            border-radius: 2rem !important;                                        border: 1px solid #e2e8f0 !important;                                  display: flex; flex-direction: column;                                 padding: 1.5rem;                                                       margin-bottom: 0.5rem;
            box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.03);
        }
        .delivery-row td { display: block; padding: 0.75rem 0 !important; width: 100%; border: none !important; }
        .dispatch-wrapper {                                                        display: flex;                                                         flex-wrap: wrap;                                                       gap: 0.75rem;
            justify-content: flex-start !important;
            padding-top: 1.25rem !important;                                       border-top: 1px dashed #e2e8f0;                                    }
    }

    .progress-bar-container { background: #f1f5f9; border-radius: 999px; height: 8px; width: 100%; overflow: hidden; }
    .progress-bar-fill { height: 100%; transition: width 1s cubic-bezier(0.4, 0, 0.2, 1); }
    .leaflet-routing-container, .leaflet-routing-error { display: none !important; }                                                              .btn-action { transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1); cursor: pointer; }
    .btn-action:active { transform: scale(0.95); }

    /* Custom SweetAlert Styling to match theme */
    .swal2-popup { border-radius: 2rem !important; font-family: inherit !important; }
</style>                                                               
<div class="min-h-screen bg-[#f8fafc] pb-20">                              <div class="max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 py-6 md:py-10">
        <div class="flex flex-col lg:flex-row lg:items-end justify-between gap-6 mb-10">                                                                  <div>                                                                      <span class="text-indigo-600 font-bold text-xs uppercase tracking-[0.2em] mb-2 block">Logistics Management</span>                             <h1 class="text-4xl md:text-5xl font-black text-slate-900 tracking-tighter uppercase">Fleet Command</h1>
            </div>

            <div class="flex flex-col sm:flex-row items-center gap-3 w-full lg:w-auto">
                <div class="relative w-full sm:w-72">
                    <input type="text" id="fleetSearch" onkeyup="filterFleet()" placeholder="Search Pilot or Order #"                                                    class="w-full pl-5 pr-4 py-4 bg-white border border-slate-200 rounded-2xl focus:ring-4 focus:ring-indigo-500/10 focus:border-indigo-500 outline-none font-bold text-sm transition-all shadow-sm">
                </div>
                <div class="flex gap-2 w-full sm:w-auto">
                    <button onclick="toggleMapMode()" id="map-toggle-btn" class="flex-1 sm:flex-none bg-slate-900 text-white px-6 py-4 rounded-2xl font-black text-[10px] uppercase tracking-widest btn-action">🛰️ Satellite</button>
                    <a href="{{ url_for('deliveries_bp.add_delivery') }}" class="flex-1 sm:flex-none bg-indigo-600 text-white px-6 py-4 rounded-2xl font-black text-[10px] uppercase tracking-widest text-center shadow-lg shadow-indigo-200 btn-action">+ New Shipment</a>
                </div>                                                             </div>                                                             </div>                                                         
        <div class="relative mb-12">                                               <div id="map" class="h-[450px] md:h-[600px] w-full border-4 border-white shadow-2xl z-10"></div>
        </div>                                                         
        <div class="bg-transparent lg:bg-white lg:rounded-[2.5rem] lg:border lg:border-slate-100 lg:shadow-sm overflow-hidden">
            <table class="w-full text-left border-collapse responsive-table" id="deliveryTable">                                                              <thead class="bg-slate-50/50 border-b border-slate-100">                                                                                          <tr>
                        <th class="px-10 py-6 text-[10px] font-black uppercase text-slate-400 tracking-widest">Shipment Details</th>                                  <th class="px-10 py-6 text-[10px] font-black uppercase text-slate-400 tracking-widest text-center">Telemetry</th>                             <th class="px-10 py-6 text-[10px] font-black uppercase text-slate-400 tracking-widest text-right">Dispatch Control</th>                                                                                          </tr>
                </thead>                                                               <tbody class="divide-y divide-slate-50">                                   {% for d in deliveries %}
                    <tr class="delivery-row hover:bg-slate-50/50 transition-all" id="row-{{ d.id }}">
                        <td class="px-10 py-6">
                            <div class="flex items-center gap-5">
                                <div id="dot-{{ d.tracking_token }}" class="w-4 h-4 rounded-full bg-slate-200 ring-8 ring-slate-50"></div>
                                <div>                                                                      <div class="text-xl font-black text-slate-900 tracking-tight order-id">#{{ d.order_number }}</div>
                                    <div class="text-[11px] font-black text-indigo-600 uppercase tracking-widest mt-0.5 pilot-name">
                                        Pilot: {{ d.driver.username if d.driver else 'Unassigned' }}
                                    </div>
                                </div>
                            </div>
                        </td>
                        <td class="px-10 py-6">
                            <div class="flex flex-col gap-3 max-w-[280px] lg:mx-auto">
                                <div class="flex justify-between items-center">
                                    <div class="flex gap-1.5">
                                        <span class="bg-slate-900 text-white text-[9px] font-black px-2 py-1 rounded-md uppercase">ETA <span id="eta-{{ d.tracking_token }}">{{ d.eta_mins }}</span>M</span>
                                        <span class="bg-indigo-100 text-indigo-700 text-[9px] font-black px-2 py-1 rounded-md uppercase"><span id="km-{{ d.tracking_token }}">{{ d.remaining_km }}</span> KM</span>
                                    </div>                                                                 <span class="text-[10px] font-black text-slate-400" id="percent-{{ d.tracking_token }}">{{ d.progress }}%</span>                                                                                                 </div>                                                                 <div class="progress-bar-container">                                       <div id="progress-bar-{{ d.tracking_token }}" class="progress-bar-fill bg-indigo-600" style="width: {{ d.progress }}%;"></div>                                                                                   </div>
                            </div>
                        </td>                                                                  <td class="px-10 py-6">
                            <div class="dispatch-wrapper lg:justify-end">                                                                                                     <div class="control-group bg-slate-100 p-1.5 rounded-2xl flex gap-1 mr-2">                                                                        <button onclick="focusOnTruck('{{ d.tracking_token }}')" class="p-2.5 hover:bg-white rounded-xl transition-all btn-action" title="Locate">🎯</button>
                                    <button onclick="regenerateToken({{ d.id }})" class="p-2.5 hover:bg-white rounded-xl transition-all btn-action" title="Refresh Link">🔄</button>                                                                     <button onclick="terminateTracking({{ d.id }}, '{{ d.order_number }}')" class="p-2.5 hover:bg-red-50 text-red-500 rounded-xl transition-all btn-action" title="End Session">🚫</button>
                                </div>
                                                                                                       <div class="action-group flex gap-2">
                                    {% if d.driver and d.driver.phone_number %}                                                                                                   <button onclick="shareWhatsAppPilot('{{ d.driver.phone_number }}', '{{ d.order_number }}', '{{ d.tracking_token }}')"                                                                                                        class="bg-slate-900 text-white px-5 py-3.5 rounded-2xl text-[10px] font-black uppercase tracking-widest btn-action">
                                        🏎️ Pilot                                                            </button>
                                    {% else %}
                                    <button onclick="promptPhoneUpdate('driver', '{{ d.driver.id if d.driver else '' }}', '{{ d.driver.username if d.driver else 'Pilot' }}')"
                                            class="bg-amber-100 text-amber-700 px-5 py-3.5 rounded-2xl text-[10px] font-black uppercase tracking-widest btn-action">                                                                                         + Phone                                                            </button>                                                              {% endif %}
                                    <button onclick="shareWhatsAppClient('{{ d.customer.phone if d.customer else '' }}', '{{ d.order_number }}', '{{ d.tracking_token }}')"                                                                                      class="bg-emerald-600 text-white px-5 py-3.5 rounded-2xl text-[10px] font-black uppercase tracking-widest shadow-lg shadow-emerald-100 btn-action">
                                        📱 Client
                                    </button>
                                    <button onclick="manualShare('{{ d.order_number }}', '{{ d.tracking_token }}')"
                                            class="bg-blue-50 text-blue-600 p-3.5 rounded-2xl hover:bg-blue-100 transition-all btn-action">                                           📤
                                    </button>                                                          </div>                                                             </div>
                        </td>                                                              </tr>
                    {% endfor %}
                </tbody>                                                           </table>                                                           </div>
    </div>                                                             </div>                                                                                                                                        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script><script src="https://unpkg.com/leaflet-routing-machine@3.2.12/dist/leaflet-routing-machine.js"></script>                                      
<script>                                                                   // 1. GLOBAL VARIABLES                                                 var mapInstance = null;
    var markers = {};                                                      var destMarkers = {};
    var routingControls = {};
    var isSatellite = false;
    var streetLayer = L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', { attribution: '©OSM' });
    var satelliteLayer = L.tileLayer('https://{s}.google.com/vt/lyrs=s,h&x={x}&y={y}&z={z}', { subdomains:['mt0','mt1','mt2','mt3'], attribution: '©Google' });                                                          var routeColors = ['#6366f1', '#f59e0b', '#10b981', '#ec4899', '#8b5cf6'];
    var deliveryTokens = { {% for d in deliveries %} "{{ d.id }}": "{{ d.tracking_token }}", {% endfor %} };                                      const CSRF_TOKEN = "{{ csrf_token() if csrf_token else '' }}";

    // 2. MAP CORE FUNCTIONS
    function initMap() {
        const container = document.getElementById('map');
        if (!container) return;                                                if (mapInstance) { mapInstance.remove(); }                             mapInstance = L.map('map', { zoomControl: false, layers: [streetLayer] }).setView([12.0022, 8.5920], 12);                                                                                                            syncFleet();                                                           setInterval(syncFleet, 5000);                                      }                                                                  
    function toggleMapMode() {                                                 const btn = document.getElementById('map-toggle-btn');                 if (!isSatellite) {
            mapInstance.removeLayer(streetLayer);
            satelliteLayer.addTo(mapInstance);                                     btn.innerHTML = "🗺️ Street";
            btn.classList.replace('bg-slate-900', 'bg-indigo-600');                isSatellite = true;                                                } else {
            mapInstance.removeLayer(satelliteLayer);                               streetLayer.addTo(mapInstance);                                        btn.innerHTML = "🛰️ Satellite";
            btn.classList.replace('bg-indigo-600', 'bg-slate-900');
            isSatellite = false;                                               }                                                                  }

    function syncFleet() {
        Object.keys(deliveryTokens).forEach((id, index) => {                       const token = deliveryTokens[id];
            fetch(`/deliveries/track/api/${token}`)
                .then(res => res.json())                                               .then(data => {
                    if (!data.lat || !data.lng) return;                                    const color = routeColors[index % routeColors.length];
                    const currentPos = L.latLng(data.lat, data.lng);
                    const destPos = L.latLng(data.dest_lat, data.dest_lng);                                                                   
                    updateTableRow(token, data, color);

                    if (!markers[id]) {
                        markers[id] = L.marker(currentPos, {
                            icon: L.divIcon({
                                className: 'truck-node-container',                                     html: `<div class="truck-node-pulse" style="background: ${color}44"></div>
                                       <div class="truck-node-dot" style="background: ${color}"></div>
                                       <div class="map-label label-pilot" style="position:absolute; bottom:25px; left:50%; transform:translateX(-50%);">
                                            ${data.driver_name || 'Pilot'}
                                       </div>`,                                                        iconSize: [14,14], iconAnchor: [7,7]
                            })                                                                 }).addTo(mapInstance);
                    } else { markers[id].setLatLng(currentPos); }
                                                                                           if (!destMarkers[id]) {
                        destMarkers[id] = L.marker(destPos, {
                            icon: L.divIcon({
                                className: 'dest-node-container',
                                html: `<div class="map-label label-client" style="position:absolute; bottom:35px; left:50%; transform:translateX(-50%);">
                                            Client #${data.order_number}
                                       </div>                                                                 <svg width="30" height="30" viewBox="0 0 24 24" fill="${color}">
                                            <path d="M12 2C8.13 2 5 5.13 5 9C5 14.25 12 22 12 22C12 22 19 14.25 19 9C19 5.13 15.87 2 12 2z"/><circle fill="white" cx="12" cy="9" r="2.5"/>                                                                  </svg>`,                                                        iconSize: [30,30], iconAnchor: [15,30]
                            })
                        }).addTo(mapInstance);                                             }

                    if (!routingControls[id]) {
                        routingControls[id] = L.Routing.control({
                            waypoints: [currentPos, destPos],
                            router: L.Routing.osrmv1({ serviceUrl: `https://router.project-osrm.org/route/v1` }),
                            lineOptions: { styles: [{ color: color, opacity: 0.5, weight: 5, dashArray: '5, 10' }] },                                                     createMarker: () => null,
                            addWaypoints: false, show: false                                   }).addTo(mapInstance);                                             } else { routingControls[id].setWaypoints([currentPos, destPos]); }                                                                       });
        });
    }                                                                  
    function updateTableRow(token, data, color) {                              const dot = document.getElementById(`dot-${token}`);                   const progressBar = document.getElementById(`progress-bar-${token}`);                                                                         const percentText = document.getElementById(`percent-${token}`);                                                                              const kmSpan = document.getElementById(`km-${token}`);
        const etaSpan = document.getElementById(`eta-${token}`);       
        if(dot) dot.style.backgroundColor = color;
        if(progressBar) {
            progressBar.style.backgroundColor = color;                             progressBar.style.width = data.progress + "%";
        }                                                                      if(percentText) percentText.innerText = data.progress + "%";           if(kmSpan) kmSpan.innerText = data.remaining_km;                       if(etaSpan) etaSpan.innerText = data.eta_mins;
    }

    // 3. ACTION FUNCTIONS WITH SWEETALERT                                 function terminateTracking(id, num) {
        Swal.fire({                                                                title: 'End Session?',
            text: `Stop live tracking for Order #${num}?`,
            icon: 'warning',                                                       showCancelButton: true,
            confirmButtonColor: '#ef4444',
            confirmButtonText: 'Yes, terminate',
            cancelButtonText: 'Cancel'
        }).then((result) => {
            if (result.isConfirmed) {                                                  fetch(`/deliveries/terminate/${id}`, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': CSRF_TOKEN }                             }).then(() => {
                    Swal.fire('Terminated!', 'Session closed.', 'success');
                    setTimeout(() => location.reload(), 1000);
                });                                                                }
        });                                                                }
                                                                           function regenerateToken(id) {                                             Swal.fire({                                                                title: 'New Tracking Link?',
            text: 'This will invalidate the existing link.',                       icon: 'info',                                                          showCancelButton: true,                                                confirmButtonColor: '#6366f1',
            confirmButtonText: 'Regenerate'
        }).then((result) => {
            if (result.isConfirmed) {
                fetch(`/deliveries/regenerate_token/${id}`, {
                    method: 'POST',                                                        headers: { 'X-CSRFToken': CSRF_TOKEN }
                }).then(() => {                                                            Swal.fire('Refreshed!', 'New link generated.', 'success');
                    setTimeout(() => location.reload(), 1000);
                });                                                                }
        });                                                                }

    async function promptPhoneUpdate(type, id, name) {
        if (!id) return Swal.fire('Error', `Assign a ${type} first.`, 'error');

        const { value: num } = await Swal.fire({                                   title: `Contact Update`,                                               text: `Enter WhatsApp number for ${name}:`,
            input: 'text',                                                         inputValue: '080',                                                     showCancelButton: true,
            inputValidator: (value) => {
                if (!value) return 'Please enter a number';
            }
        });

        if (num) {
            fetch('/deliveries/api/update-phone', {                                    method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': CSRF_TOKEN },
                body: JSON.stringify({ type, id, phone: num })
            }).then(res => {
                if(res.ok) location.reload();
                else Swal.fire('Error', 'Update failed', 'error');
            });
        }
    }

    function manualShare(order, token) {                                       const url = getLink('track', token);
        const text = `📦 Tracking for Order #${order}: ${url}`;                if (navigator.share) {
            navigator.share({ title: `Order #${order}`, text: text, url: url }).catch(() => {});
        } else {                                                                   navigator.clipboard.writeText(text).then(() => {                           Swal.fire({                                                                toast: true, position: 'top-end', icon: 'success',
                    title: 'Link copied to clipboard!', showConfirmButton: false, timer: 2000
                });
            });
        }
    }

    function focusOnTruck(token) {
        const id = Object.keys(deliveryTokens).find(k => deliveryTokens[k] === token);
        if (markers[id]) mapInstance.flyTo(markers[id].getLatLng(), 16, { duration: 1.5 });
    }

    function getLink(type, token) {
        return `${window.location.protocol}//${window.location.host}/deliveries/${type}/${token}`;
    }

    function shareWhatsAppPilot(phone, order, token) {
        const url = getLink('drive', token);
        let clean = phone.replace(/\D/g,'');
        if (clean.startsWith('0')) clean = '234' + clean.substring(1);
        const msg = `🚀 PILOT CONTROL: Order #${order}\nTelemetry Link: ${url}`;
        window.open(`https://wa.me/${clean}?text=${encodeURIComponent(msg)}`, '_blank');                                                          }

    function shareWhatsAppClient(phone, order, token) {                        const url = getLink('track', token);
        const msg = `📦 QuikFlo Update: Order #${order}\nTrack live: ${url}`;
        let target = "";                                                       if(phone && phone !== 'None' && phone !== '') {                            let clean = phone.replace(/\D/g,'');
            if (clean.startsWith('0')) clean = '234' + clean.substring(1);
            target = clean;
        }
        window.open(`https://wa.me/${target}?text=${encodeURIComponent(msg)}`, '_blank');
    }

    function filterFleet() {
        const q = document.getElementById('fleetSearch').value.toUpperCase();                                                                         document.querySelectorAll('.delivery-row').forEach(row => {
            row.style.display = row.innerText.toUpperCase().includes(q) ? "" : "none";
        });
    }

    document.addEventListener('DOMContentLoaded', initMap);
</script>
{% endblock %}
