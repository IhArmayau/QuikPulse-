import requests
import os
from flask import current_app

def send_quikflo_sms(to, message, *args, **kwargs):
    """
    Final Production Version for BestBulkSMS.
    Handles Authorization, JSON formatting, and extra arguments.
    """
    token = os.getenv('BULKSMS_TOKEN')
    
    # Validation
    if not token or token == 'your_secret_api_token_here':
        current_app.logger.error("SMS Failure: BULKSMS_TOKEN is not set in environment.")
        return False

    # 2026 BestBulkSMS v2 Endpoint
    url = "https://bestbulksms.com.ng/api/v1/sms/create"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    # BestBulkSMS mapping
    payload = {
        'sender': 'QuikFlo',
        'to': to,
        'body': message, # v1/v2 often use 'body' for JSON requests
        'dnd': 2         # Bypass DND
    }

    try:
        # Use json=payload to ensure correct formatting
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code in [200, 201]:
            return True
        else:
            current_app.logger.error(f"BestBulkSMS API Error: {response.status_code} - {response.text}")
            return False
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
