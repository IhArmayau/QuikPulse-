# app/utils/plan_mapper.py

PLAN_LIMITS = {
    'free': {
        'name': 'Starter',
        'max_products': 20,
        'max_branches': 1,
        'max_staff': 2,
        'branding': False,
        'invoice_limit': 50,
        'deliveries_per_month': 20
    },
    'business': {  # Matches your billing.html logic
        'name': 'Business',
        'max_products': 1000,
        'max_branches': 5,
        'max_staff': 15,
        'branding': True,
        'invoice_limit': 1000,
        'deliveries_per_month': 500
    },
    'premium': {  # Matches your billing.html logic
        'name': 'Premium',
        'max_products': 999999,
        'max_branches': 20,
        'max_staff': 100,
        'branding': True,
        'invoice_limit': 999999,
        'deliveries_per_month': 999999
    }
}

# Mapping Paystack Plan Codes (from your Paystack Dashboard) to our internal keys
PAYSTACK_MAP = {
    'PLN_your_business_code': 'business',
    'PLN_your_premium_code': 'premium'
}

def get_limits_for_plan(plan_identifier):
    """
    Returns limits for a given plan. 
    Accepts internal names ('business'), Paystack codes ('PLN_xxx'), or IDs (1, 2, 3).
    """
    # 1. Check if it's a Paystack Plan Code
    if plan_identifier in PAYSTACK_MAP:
        return PLAN_LIMITS[PAYSTACK_MAP[plan_identifier]]

    # 2. Check if it's an internal key (string)
    if plan_identifier in PLAN_LIMITS:
        return PLAN_LIMITS[plan_identifier]

    # 3. Handle Numeric IDs from Database (if plan.id is passed)
    # Mapping ID 1=Free, 2=Business, 3=Premium (Adjust based on your DB)
    id_map = {1: 'free', 2: 'business', 3: 'premium'}
    if isinstance(plan_identifier, int) or (isinstance(plan_identifier, str) and plan_identifier.isdigit()):
        key = id_map.get(int(plan_identifier), 'free')
        return PLAN_LIMITS[key]

    # Fallback to Free
    return PLAN_LIMITS['free']
