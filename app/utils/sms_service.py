import requests
import os
from flask import current_app

def send_quikflo_sms(to, message, *args, **kwargs):
    """
    Sends SMS via BestBulkSMS API with Bearer Token Authorization.
    """
    token = os.getenv('BULKSMS_TOKEN')
    if not token or token == 'your_secret_api_token_here':
        current_app.logger.error("SMS Not Sent: BULKSMS_TOKEN is missing or default.")
        return False

    url = "https://bestbulksms.com.ng/api/sms/send"

    # 1. THE FIX: Add the Authorization Header
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    # 2. Updated Payload (Standard BestBulkSMS fields)
    payload = {
        'sender': 'QuikFlo',
        'to': to,
        'message': message,
        'type': '0',
        'routing': '3'  # 3 is usually Corporate/DND route
    }

    try:
        # Use json=payload and include the headers
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code == 200 or response.status_code == 201:
            return True
        else:
            # This will now capture the specific error if it still fails
            current_app.logger.error(f"SMS API Error: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
