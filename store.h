~/.../templates/pages $ cat public_store.html
{% extends "base_external.html" %}
{% block content %}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&family=Inter:wght@400;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/animate.css/4.1.1/animate.min.css" />
<style>
    :root {
        --brand-color: {{ org.primary_color if (org.primary_color and org.primary_color.startswith('#')) else ('#' + org.primary_color if org.primary_color else '#4f46e5') }};
        --brand-color-soft: var(--brand-color)15;
        --font-main: 'Plus Jakarta Sans', sans-serif;
        --font-body: 'Inter', sans-serif;
    }

    body {
        font-family: var(--font-body);
        scroll-behavior: smooth;
        overflow-x: hidden;
    }

    h1, h2, h3, h4, .font-heading {
        font-family: var(--font-main);
    }

    .glass-nav {
        background: rgba(255, 255, 255, 0.75);
        backdrop-filter: blur(20px) saturate(180%);
        -webkit-backdrop-filter: blur(20px) saturate(180%);
    }

    .product-card {
        transition: all 0.5s cubic-bezier(0.23, 1, 0.32, 1);
        border: 1px solid rgba(0, 0, 0, 0.05);
    }

    .product-card:hover {
        transform: translateY(-12px);
        box-shadow: 0 40px 80px -15px rgba(0, 0, 0, 0.1);
        border-color: var(--brand-color-soft);
    }

    .image-slider {
        display: flex;
        transition: transform 0.5s ease-in-out;
    }

    .slider-dot.active {
        background-color: var(--brand-color) !important;
        width: 1.5rem;
    }

    #floating-cart {
        transform: translateY(120px) scale(0.9);
        transition: all 0.6s cubic-bezier(0.34, 1.56, 0.64, 1);
    }

    #floating-cart.visible {
        transform: translateY(0) scale(1);
    }

    .hero-gradient {
        background: linear-gradient(135deg, var(--brand-color) 0%, #000 100%);
    }

    .custom-scrollbar::-webkit-scrollbar {
        width: 4px;
    }

    .custom-scrollbar::-webkit-scrollbar-thumb {
        background: var(--brand-color);
        border-radius: 10px;
    }
</style>

<div class="min-h-screen bg-[#FDFDFE] dark:bg-slate-950 text-slate-900 dark:text-slate-100 pb-24">
    {# Top Announcement Bar #}
    <div class="bg-slate-900 dark:bg-indigo-600 text-white py-2.5 overflow-hidden">
        <div class="flex items-center justify-center gap-2">
            <span class="w-1.5 h-1.5 rounded-full bg-green-400 animate-pulse"></span>
            <p class="text-[9px] font-black tracking-[0.3em] uppercase">Verified Secured Store: {{ org.name }}</p>
        </div>
    </div>

    {# Navigation #}
    <nav class="glass-nav sticky top-0 z-50 border-b border-slate-200/50 dark:border-slate-800/50">
        <div class="max-w-7xl mx-auto px-6 h-20 flex items-center justify-between">
            <div class="flex items-center gap-4">
                {% if org.logo_path %}
                <img src="{{ url_for('static', filename='uploads/logos/' + org.logo_path) }}" class="h-9 w-auto object-contain">
                {% else %}
                <div class="w-10 h-10 rounded-2xl flex items-center justify-center font-black text-white shadow-xl" style="background: linear-gradient(135deg, var(--brand-color), #000)">
                    {{ org.name[0] }}
                </div>
                {% endif %}
                <div class="flex flex-col">
                    <span class="font-extrabold text-xl tracking-tighter leading-none">{{ org.name }}</span>
                    {% if org.store_description %}
                    <span class="text-[8px] font-black uppercase tracking-widest text-slate-400 mt-1">{{ org.store_description[:40] }}...</span>
                    {% endif %}
                </div>
            </div>
            <button onclick="toggleCart()" class="relative group p-3 rounded-2xl bg-slate-100/80 dark:bg-slate-800 transition-all hover:ring-2 ring-indigo-500/20">
                <i class="fas fa-shopping-bag text-sm"></i>
                <span id="nav-cart-count" class="absolute -top-1 -right-1 bg-red-500 text-white text-[9px] font-black w-5 h-5 rounded-full flex items-center justify-center border-2 border-white dark:border-slate-900 hidden animate__animated animate__bounceIn">0</span>
            </button>
        </div>
    </nav>

    {# Hero Section #}
    <header class="max-w-7xl mx-auto px-6 pt-12">
        <div class="relative rounded-[3.5rem] hero-gradient text-white p-12 md:p-24 overflow-hidden shadow-2xl">
            <div class="max-w-2xl relative z-10">
                <div class="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-white/10 border border-white/10 mb-6 backdrop-blur-md">
                    <span class="text-[10px] font-black uppercase tracking-widest text-white/80">Exclusive Collection 2026</span>
                </div>
                <h1 class="text-6xl md:text-8xl font-black tracking-tight leading-[0.85] mb-8 animate__animated animate__fadeInUp">
                    {{ org.welcome_text or 'Modern Shopping.' }}
                </h1>
                <p class="text-white/70 text-lg md:text-xl font-medium max-w-md mb-10 leading-relaxed">
                    {{ org.store_description or 'Premium selections curated by ' + org.name }}
                </p>
                <div class="flex gap-4 items-center">
                    <div class="flex -space-x-3">
                        <img class="w-10 h-10 rounded-full border-4 border-slate-900" src="https://i.pravatar.cc/100?u=1" />
                        <img class="w-10 h-10 rounded-full border-4 border-slate-900" src="https://i.pravatar.cc/100?u=2" />
                    </div>
                    <div class="text-xs">
                        <p class="font-black text-white">4.9/5 Rating</p>
                        <p class="text-white/50 font-bold">Trusted Store</p>
                    </div>
                </div>
            </div>
            <div class="absolute -right-20 -bottom-20 w-[500px] h-[500px] rounded-full opacity-40" style="background: var(--brand-color); filter: blur(110px);"></div>
        </div>
    </header>

    {# Product Grid #}
    <main class="max-w-7xl mx-auto px-6 py-20">
        <div class="flex items-end justify-between mb-12">
            <div>
                <p class="text-[10px] font-black uppercase tracking-[0.4em] mb-2" style="color: var(--brand-color)">Curated List</p>
                <h2 class="text-4xl font-black tracking-tighter">New Arrivals</h2>
            </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-8">
            {% for product in products %}
            <div class="product-card group bg-white dark:bg-slate-900 rounded-[3rem] overflow-hidden flex flex-col">
                <div class="relative aspect-square overflow-hidden bg-slate-50">
                    <div class="image-slider h-full" id="slider-{{ product.id }}">
                        {% if product.gallery %}
                        {% for img in product.gallery %}
                        <img src="{{ url_for('static', filename='uploads/products/' + img.image_path) }}" class="w-full h-full object-cover flex-shrink-0" loading="lazy">
                        {% endfor %}
                        {% else %}
                        <img src="https://placehold.co/600x600?text=No+Image" class="w-full h-full object-cover">
                        {% endif %}
                    </div>
                    {% if product.gallery|length > 1 %}
                    <div class="absolute bottom-4 left-0 right-0 flex justify-center gap-1.5">
                        {% for img in product.gallery %}
                        <div class="slider-dot w-1.5 h-1.5 rounded-full bg-white/40 transition-all cursor-pointer {{ 'active' if loop.first }}" onclick="moveSlider('{{ product.id }}', {{ loop.index0 }})"></div>
                        {% endfor %}
                    </div>
                    {% endif %}
                    <div class="absolute top-6 left-6">
                        {% if product.stock_quantity < 10 %}
                        <div class="bg-red-500/90 backdrop-blur-md text-white px-3 py-1.5 rounded-full text-[9px] font-black uppercase tracking-widest flex items-center gap-2">
                            <span class="w-1 h-1 bg-white rounded-full animate-ping"></span> Low Stock
                        </div>
                        {% endif %}
                    </div>
                </div>
                <div class="p-8 flex flex-col flex-1">
                    <h3 class="text-xl font-extrabold mb-1 tracking-tight text-slate-800 dark:text-white">{{ product.name }}</h3>
                    <p class="text-slate-400 text-[10px] mb-4 font-bold uppercase tracking-widest">{{ product.category or 'Premium' }}</p>
                    {% if product.description %}
                    <p class="text-slate-500 text-xs line-clamp-2 mb-6 leading-relaxed">
                        {{ product.description }}
                    </p>
                    {% endif %}
                    <div class="mt-auto flex items-center justify-between bg-slate-50 dark:bg-slate-800/50 p-4 rounded-3xl">
                        <div class="flex flex-col">
                            <span class="text-[9px] font-black text-slate-400 uppercase">Price</span>
                            <span class="text-xl font-black tracking-tighter">₦{{ "{:,}".format(product.price) }}</span>
                        </div>
                        <button onclick="addToCart('{{ product.id }}', '{{ product.name|e }}', '{{ product.price }}', '{{ product.stock_quantity }}')" class="w-12 h-12 rounded-2xl flex items-center justify-center text-white transition-all active:scale-75 shadow-lg transform hover:rotate-6" style="background-color: var(--brand-color)">
                            <i class="fas fa-plus"></i>
                        </button>
                    </div>
                </div>
            </div>
            {% endfor %}
        </div>
    </main>

    {# Floating Cart #}
    <div id="floating-cart" class="fixed bottom-8 right-8 z-[150] hidden">
        <button onclick="toggleCart()" class="bg-slate-900 text-white pl-4 pr-8 py-4 rounded-full shadow-2xl flex items-center gap-4 font-black text-sm active:scale-95 transition-all">
            <div class="w-10 h-10 rounded-full flex items-center justify-center text-xs" style="background-color: var(--brand-color)">
                <i class="fas fa-shopping-bag"></i>
            </div>
            <div class="text-left">
                <p class="text-[9px] uppercase tracking-widest text-slate-400 leading-none mb-1">Items: <span id="cart-item-count">0</span></p>
                <p id="cart-total-float" class="text-base tracking-tighter">₦0.00</p>
            </div>
        </button>
    </div>

    {# Checkout Modal #}
    <div id="checkoutModal" class="fixed inset-0 z-[200] hidden">
        <div class="absolute inset-0 bg-slate-950/60 backdrop-blur-xl transition-opacity duration-500" onclick="toggleCart()"></div>
        <div id="modalPanel" class="absolute bottom-0 right-0 md:top-0 md:max-w-[500px] w-full bg-white dark:bg-slate-900 md:rounded-l-[4rem] p-8 md:p-12 transform translate-x-full transition-all duration-700 flex flex-col h-full overflow-y-auto">
            <div class="flex justify-between items-center mb-10">
                <div>
                    <h3 class="text-3xl font-black tracking-tighter">Your Bag</h3>
                    <p class="text-xs text-slate-400 font-bold uppercase tracking-widest">Secured Checkout</p>
                </div>
                <button onclick="toggleCart()" class="w-12 h-12 rounded-2xl bg-slate-50 dark:bg-slate-800 flex items-center justify-center">
                    <i class="fas fa-times text-xs"></i>
                </button>
            </div>

            <div id="cart-items" class="flex-none space-y-4 pr-2 mb-8"></div>

            <form action="{{ url_for('storefront.place_order', slug=org.slug) }}" method="POST" class="space-y-6 pb-12" id="checkoutForm">
                <input type="hidden" name="cart_data" id="cart_data_input">
                <input type="hidden" name="lat" id="lat_input">
                <input type="hidden" name="lng" id="lng_input">

                <div class="bg-slate-50 dark:bg-slate-800/50 p-6 rounded-[2.5rem] space-y-4">
                    <p class="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-2">Contact & Delivery</p>

                    <input type="text" name="name" id="customer_name_input" required placeholder="Full Name" class="w-full bg-white dark:bg-slate-900 border-none rounded-2xl p-5 text-sm font-bold shadow-sm focus:ring-2 ring-indigo-500 outline-none">

                    <input type="tel" name="phone" id="phone_input" required placeholder="WhatsApp Number" class="w-full bg-white dark:bg-slate-900 border-none rounded-2xl p-5 text-sm font-bold shadow-sm focus:ring-2 ring-indigo-500 outline-none">

                    <button type="button" onclick="getLocation()" id="locationBtn" class="w-full flex items-center justify-between bg-white dark:bg-slate-900 p-5 rounded-2xl text-sm font-bold shadow-sm hover:bg-indigo-50 transition-all border-2 border-slate-200">
                        <span id="locationStatus">Pin Delivery Spot</span>
                        <i class="fas fa-location-arrow text-indigo-500"></i>
                    </button>

                    <input type="text" name="address" required placeholder="Street Address / House No." class="w-full bg-white dark:bg-slate-900 border-none rounded-2xl p-5 text-sm font-bold shadow-sm focus:ring-2 ring-indigo-500 outline-none">
                </div>

                {# Settlement Details Section #}
                {% if org.bank_name and org.account_number %}
                <div class="bg-indigo-50 dark:bg-indigo-900/20 p-6 rounded-[2.5rem] border border-indigo-100 dark:border-indigo-800/50">
                    <p class="text-[10px] font-black text-indigo-500 uppercase tracking-widest mb-3 ml-2">Transfer Settlement Details</p>
                    <div class="space-y-2">
                        <div class="flex justify-between items-center">
                            <span class="text-[10px] font-bold text-slate-500">Bank Name</span>
                            <span class="text-[11px] font-black uppercase text-slate-800 dark:text-indigo-200">{{ org.bank_name }}</span>
                        </div>
                        <div class="flex justify-between items-center">
                            <span class="text-[10px] font-bold text-slate-500">Account Number</span>
                            <div class="flex items-center gap-2">
                                <span id="acc_num_val" class="text-sm font-black tracking-widest text-slate-900 dark:text-white">{{ org.account_number }}</span>
                                <button type="button" onclick="copyToClipboard('{{ org.account_number }}')" class="p-2 hover:bg-white rounded-lg transition-colors text-indigo-500 active:scale-90">
                                    <i class="far fa-copy text-xs"></i>
                                </button>
                            </div>
                        </div>
                        {% if org.account_name %}
                        <div class="flex justify-between items-center">
                            <span class="text-[10px] font-bold text-slate-500">Account Name</span>
                            <span class="text-[11px] font-black text-slate-800 dark:text-indigo-200">{{ org.account_name }}</span>
                        </div>
                        {% endif %}
                    </div>
                </div>
                {% endif %}

                <div class="pt-4">
                    <div class="flex justify-between items-end">
                        <span class="text-sm font-black uppercase tracking-widest mb-1">Total to Pay</span>
                        <span id="calc_total" class="text-4xl font-black tracking-tighter" style="color: var(--brand-color)">₦0.00</span>
                    </div>
                </div>
                <button type="submit" id="submitBtn" class="w-full py-7 rounded-[2.5rem] text-white font-black uppercase tracking-[0.3em] shadow-2xl transition-all flex items-center justify-center gap-4" style="background: linear-gradient(135deg, var(--brand-color), #000)">
                    <span>Place Order</span>
                    <i class="fas fa-arrow-right text-xs"></i>
                </button>
            </form>
        </div>
    </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/sweetalert2@11"></script>
<script>
    let cart = [];

    // GEOLOCATION LOGIC - FIXED
    function getLocation() {
        const btn = document.getElementById('locationBtn');
        const status = document.getElementById('locationStatus');

        if (navigator.geolocation) {
            status.innerText = "Accessing GPS...";
            btn.classList.add('animate-pulse');

            // Added explicit options for high accuracy
            const geoOptions = {
                enableHighAccuracy: true,
                timeout: 10000,
                maximumAge: 0
            };

            navigator.geolocation.getCurrentPosition(
                (position) => {
                    document.getElementById('lat_input').value = position.coords.latitude;
                    document.getElementById('lng_input').value = position.coords.longitude;

                    status.innerText = "Spot Pinned ✓";
                    status.style.color = "#10b981";
                    btn.classList.remove('animate-pulse');
                    btn.style.borderColor = "#10b981";
                    btn.style.borderWidth = "2px";
                },
                (error) => {
                    btn.classList.remove('animate-pulse');
                    if(error.code == 1) status.innerText = "Location Denied";
                    else if(error.code == 2) status.innerText = "GPS Unavailable";
                    else status.innerText = "GPS Timeout";
                    console.warn("Geolocation error:", error);
                },
                geoOptions
            );
        } else {
            status.innerText = "GPS Not Supported";
        }
    }

    function copyToClipboard(text) {
        navigator.clipboard.writeText(text).then(() => {
            const Toast = Swal.mixin({
                toast: true,
                position: 'top-end',
                showConfirmButton: false,
                timer: 2000,
                timerProgressBar: true,
                background: '#0f172a',
                color: '#ffffff'
            });
            Toast.fire({
                icon: 'success',
                title: 'Account number copied!'
            });
        });
    }

    function moveSlider(productId, index) {
        const slider = document.getElementById(`slider-${productId}`);
        const dots = slider.parentElement.querySelectorAll('.slider-dot');
        slider.style.transform = `translateX(-${index * 100}%)`;
        dots.forEach((dot, i) => { dot.classList.toggle('active', i === index); });
    }

    function addToCart(id, name, price, stock) {
        const existing = cart.find(item => item.id === id);
        if (existing) {
            if (existing.qty < stock) existing.qty++;
        } else {
            cart.push({ id, name, price: parseFloat(price), qty: 1, stock: parseInt(stock) });
        }
        renderCart();
        showFloatingCart();
    }

    function renderCart() {
        const container = document.getElementById('cart-items');
        const navCount = document.getElementById('nav-cart-count');
        const floatCount = document.getElementById('cart-item-count');
        container.innerHTML = '';
        let total = 0;
        let itemsCount = 0;

        if (cart.length === 0) {
            container.innerHTML = `<div class="text-center py-20"><i class="fas fa-shopping-bag text-4xl text-slate-200 mb-4"></i><p class="text-slate-400 font-bold uppercase text-[10px] tracking-widest">Your bag is empty</p></div>`;
        }

        cart.forEach((item, index) => {
            total += item.price * item.qty;
            itemsCount += item.qty;
            container.innerHTML += `
                <div class="flex items-center gap-5 bg-slate-50 dark:bg-slate-800/50 p-5 rounded-[2rem]">
                    <div class="flex-1 min-w-0 text-left">
                        <p class="font-black text-sm tracking-tight truncate text-slate-900 dark:text-white">${item.name}</p>
                        <p class="text-xs font-bold" style="color: var(--brand-color)">₦${item.price.toLocaleString()}</p>
                    </div>
                    <div class="flex items-center bg-white dark:bg-slate-700 rounded-2xl p-1 shadow-sm">
                        <button type="button" onclick="updateQty(${index}, -1)" class="w-8 h-8 flex items-center justify-center font-bold text-slate-400">-</button>
                        <span class="w-8 text-center text-xs font-black">${item.qty}</span>
                        <button type="button" onclick="updateQty(${index}, 1)" class="w-8 h-8 flex items-center justify-center font-bold text-slate-400">+</button>
                    </div>
                </div>`;
        });

        const formattedTotal = '₦' + total.toLocaleString();
        document.getElementById('calc_total').innerText = formattedTotal;
        document.getElementById('cart-total-float').innerText = formattedTotal;
        floatCount.innerText = itemsCount;
        navCount.innerText = itemsCount;
        navCount.classList.toggle('hidden', itemsCount === 0);
        document.getElementById('cart_data_input').value = JSON.stringify(cart);
    }

    function updateQty(index, change) {
        cart[index].qty += change;
        if (cart[index].qty <= 0) cart.splice(index, 1);
        else if (cart[index].qty > cart[index].stock) cart[index].qty = cart[index].stock;
        renderCart();
        if (cart.length === 0) {
            setTimeout(() => toggleCart(), 500);
            showFloatingCart();
        }
    }

    function showFloatingCart() {
        const float = document.getElementById('floating-cart');
        if (cart.length > 0) {
            float.classList.remove('hidden');
            setTimeout(() => float.classList.add('visible'), 10);
        } else {
            float.classList.remove('visible');
            setTimeout(() => float.classList.add('hidden'), 500);
        }
    }

    function toggleCart() {
        const modal = document.getElementById('checkoutModal');
        const panel = document.getElementById('modalPanel');
        if (modal.classList.contains('hidden')) {
            modal.classList.remove('hidden');
            setTimeout(() => panel.classList.remove('translate-x-full'), 10);
            document.body.style.overflow = 'hidden';
        } else {
            panel.classList.add('translate-x-full');
            setTimeout(() => { modal.classList.add('hidden'); document.body.style.overflow = 'auto'; }, 700);
        }
    }

    document.getElementById('phone_input').addEventListener('blur', function () {
        let val = this.value.replace(/\D/g, '');
        if (val.startsWith('0')) val = '234' + val.substring(1);
        this.value = val;
    });

    document.getElementById('checkoutForm').onsubmit = function () {
        if (cart.length === 0) {
            Swal.fire('Error', 'Your bag is empty!', 'error');
            return false;
        }
        const btn = document.getElementById('submitBtn');
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Placing Order...';
    };
</script>
{% endblock %}
~/.../templates/pages $
