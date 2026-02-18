import requests
import os
from flask import current_app

def send_quikflo_sms(to, message):
    """
    Sends SMS via BulkSMSNigeria API
    """
    token = os.getenv('BULKSMS_TOKEN')
    if not token or token == 'your_secret_api_token_here':
        print(f"⚠️ SMS Not Sent (No Token): {message}")
        return False

    url = "https://www.bulksmsnigeria.com/api/v1/sms/create"
    
    # Clean phone number (ensure it starts with 234 or is formatted correctly)
    payload = {
        'api_token': token,
        'from': 'QuikFlo',
        'to': to,
        'body': message,
        'dnd': 2  # Standard setting for transactional SMS in Nigeria
    }

    try:
        response = requests.post(url, json=payload, timeout=10)
        result = response.json()
        if response.status_code == 200:
            return True
        else:
            current_app.logger.error(f"SMS API Error: {result}")
            return False
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
