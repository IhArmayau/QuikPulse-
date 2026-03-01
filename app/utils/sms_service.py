import requests
import os
from flask import current_app

def send_quikflo_sms(to, message):
    """
    Sends SMS via BestBulkSMS API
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
        result = response.json()
        
        # BestBulkSMS returns success if the status key in JSON indicates so
        # Adjusting check to be compatible with their response structure
        if response.status_code == 200:
            return True
        else:
            current_app.logger.error(f"SMS API Error: {result}")
            return False
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
