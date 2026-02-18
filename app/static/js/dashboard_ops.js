document.addEventListener('DOMContentLoaded', () => {
    // --- CONFIGURATION ---
    const actionSections = ['#compliance-section', '#approvals-section'];
    const actionBadge = document.getElementById('action-badge');

    // --- HELPER: SHOW NOTIFICATION ---
    const showToast = (message, type = 'success') => {
        const toast = document.createElement('div');
        toast.className = `fixed bottom-5 right-5 px-6 py-3 rounded-2xl font-black text-[10px] uppercase tracking-widest shadow-2xl z-[200] transition-all duration-500 transform translate-y-20 ${
            type === 'success' ? 'bg-emerald-600 text-white' : 'bg-rose-600 text-white'
        }`;
        toast.innerText = message;
        document.body.appendChild(toast);
        
        // Animate in
        setTimeout(() => toast.classList.remove('translate-y-20'), 10);
        // Remove after 3 seconds
        setTimeout(() => {
            toast.classList.add('opacity-0', 'translate-y-10');
            setTimeout(() => toast.remove(), 500);
        }, 3000);
    };

    // --- HELPER: UPDATE ACTION BADGE ---
    const updateBadge = () => {
        if (!actionBadge) return;
        let currentCount = parseInt(actionBadge.innerText);
        if (currentCount > 1) {
            actionBadge.innerText = `${currentCount - 1} ACTION REQUIRED`;
        } else {
            actionBadge.remove();
        }
    };

    // --- GENERIC AJAX HANDLER ---
    document.addEventListener('submit', async (e) => {
        const form = e.target;
        
        // Only target AJAX forms, skip if explicitly marked 'no-ajax'
        if (form.tagName !== 'FORM' || form.classList.contains('no-ajax')) return;

        e.preventDefault();
        const formData = new FormData(form);
        const submitBtn = form.querySelector('button[type="submit"]');
        const originalContent = submitBtn.innerHTML;

        try {
            submitBtn.disabled = true;
            submitBtn.innerHTML = '<i class="fas fa-spinner animate-spin"></i>';

            const response = await fetch(form.action, {
                method: 'POST',
                body: formData,
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });

            const result = await response.json();

            if (response.ok) {
                // 1. Success Notification
                showToast(result.message || 'Operation Successful');

                // 2. Handle Maintenance Toggle Specifically
                if (form.action.includes('toggle-maintenance')) {
                    location.reload(); // Maintenance is high-impact; refresh to update all UI states
                    return;
                }

                // 3. Handle Broadcasts (Clear input after success)
                if (form.action.includes('broadcast')) {
                    form.reset();
                    submitBtn.disabled = false;
                    submitBtn.innerHTML = originalContent;
                    return;
                }

                // 4. Handle Row/Card Removal (Approvals, Compliance, Status)
                const card = form.closest('.ajax-card') || form.closest('tr');
                if (card) {
                    card.style.transition = 'all 0.5s cubic-bezier(0.4, 0, 0.2, 1)';
                    card.style.opacity = '0';
                    card.style.transform = 'translateX(20px)';
                    
                    setTimeout(() => {
                        card.remove();
                        updateBadge();
                        
                        // If a section is empty, hide it
                        actionSections.forEach(id => {
                            const section = document.querySelector(id);
                            if (section && section.querySelectorAll('.ajax-card, tr').length === 0) {
                                section.style.display = 'none';
                            }
                        });
                    }, 500);
                }
            } else {
                throw new Error(result.message || 'Action failed');
            }
        } catch (error) {
            showToast(error.message, 'error');
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalContent;
        }
    });

    // --- AUTO-CLEAR SEARCH ---
    const searchInput = document.querySelector('input[name="q"]');
    if (searchInput && searchInput.value !== '') {
        const clearBtn = document.createElement('button');
        clearBtn.innerHTML = '&times;';
        clearBtn.className = 'absolute right-20 top-1/2 -translate-y-1/2 text-2xl text-slate-300 hover:text-slate-600';
        searchInput.parentElement.appendChild(clearBtn);
        clearBtn.onclick = () => {
            searchInput.value = '';
            searchInput.form.submit();
        };
    }
});
