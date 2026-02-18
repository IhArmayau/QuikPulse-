# app/utils/plan_mapper.py

PLAN_LIMITS = {
    'free': {
        'name': 'Free Tier',
        'max_products': 20,
        'max_branches': 1,
        'max_staff': 2,
        'branding': False
    },
    'PLN_basic_code': {  # Replace with your actual Paystack Plan Code
        'name': 'Basic Plan',
        'max_products': 100,
        'max_branches': 2,
        'max_staff': 5,
        'branding': False
    },
    'PLN_pro_code': {    # Replace with your actual Paystack Plan Code
        'name': 'Professional',
        'max_products': 1000,
        'max_branches': 5,
        'max_staff': 20,
        'branding': True
    },
    'PLN_ultimate_code': { # Replace with your actual Paystack Plan Code
        'name': 'Ultimate',
        'max_products': 10000,
        'max_branches': 20,
        'max_staff': 100,
        'branding': True
    }
}

def get_limits_for_plan(plan_code):
    """Returns the limit dictionary for a given plan code, falling back to free."""
    return PLAN_LIMITS.get(plan_code, PLAN_LIMITS['free'])
