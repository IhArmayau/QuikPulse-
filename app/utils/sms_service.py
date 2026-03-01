import requests
import os
from flask import current_app

def send_quikflo_sms(to, message, *args, **kwargs):
    """
    Sends SMS via BestBulkSMS v2 API.
    Fixed for 400 Bad Request and Authorization Header issues.
    """
    token = os.getenv('BULKSMS_TOKEN')
    if not token or token == 'your_secret_api_token_here':
        current_app.logger.error("SMS Error: BULKSMS_TOKEN not configured.")
        return False

    # v2 API endpoint for BestBulkSMS
    url = "https://bestbulksms.com.ng/api/v2/sms/send"

    # 1. HEADERS: Crucial for avoiding the 'Missing Authorization' error
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    # 2. PAYLOAD: Standardized for 2026 Nigerian Gateway requirements
    # Note: Using 'body' instead of 'message' for the v2 JSON spec
    payload = {
        'sender': 'QuikFlo',
        'to': to,
        'body': message,
        'dnd': 2  # Corporate/DND bypass route
    }

    try:
        # We use json=payload to send a clean JSON object
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        # Check if successful (200 or 201)
        if response.status_code in [200, 201]:
            return True
        else:
            # Log the exact error from the server (e.g., 'Insufficient Balance')
            current_app.logger.error(f"BestBulkSMS Error: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        current_app.logger.error(f"SMS Connection Failed: {str(e)}")
        return False
