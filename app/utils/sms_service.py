import requests
import os
from flask import current_app

def send_quikflo_sms(to, message, *args, **kwargs):
    """
    Final Production Version for BestBulkSMS (2026).
    Fixes: 404 URL, 401 Auth, and Positional Argument crashes.
    """
    token = os.getenv('BULKSMS_TOKEN')
    if not token or token == 'your_secret_api_token_here':
        current_app.logger.error("SMS Error: BULKSMS_TOKEN is missing or not set.")
        return False

    # EXACT URL from your screenshot
    url = "https://www.bestbulksms.com.ng/api/sms/send"

    # REQUIRED HEADERS from your screenshot
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    # REQUEST BODY (JSON) from your screenshot
    # 'to' can be a list [to] for better reliability
    payload = {
        "sender_id": "QuikFlo",
        "to": [to] if isinstance(to, str) else to,
        "message": message,
        "route": "standard"  # or 'dnd' based on your account permissions
    }

    try:
        # Use json=payload to match the Content-Type header
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        # Check for success (200 OK)
        if response.status_code == 200:
            return True
        else:
            # Log the specific API response so you can see why it failed
            current_app.logger.error(f"BestBulkSMS API Error: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
