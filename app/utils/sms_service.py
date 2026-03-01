import requests
import os
from flask import current_app

def send_quikflo_sms(to, message, *args, **kwargs):
    """
    Sends SMS via BestBulkSMS API.
    *args and **kwargs added to prevent 'positional argument' crashes 
    if the app passes extra data (like a sender ID).
    """
    token = os.getenv('BULKSMS_TOKEN')
    if not token or token == 'your_secret_api_token_here':
        print(f"⚠️ SMS Not Sent (No Token): {message}")
        return False

    # Updated endpoint for BestBulkSMS
    url = "https://bestbulksms.com.ng/api/sms/send"

    # BestBulkSMS specific parameter mapping
    payload = {
        'api_key': token,
        'sender': 'QuikFlo',
        'to': to,
        'message': message,
        'type': '0',       # 0 for plain text
        'routing': '3'     # 3 is the Corporate/DND route for BestBulkSMS
    }

    try:
        # BestBulkSMS usually expects form-data/query params rather than JSON
        response = requests.post(url, params=payload, timeout=10)
        
        # We check status_code first to ensure the request actually hit the server
        if response.status_code == 200:
            return True
        else:
            # We log the raw text if json parsing fails
            current_app.logger.error(f"SMS API Error: {response.text}")
            return False
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
