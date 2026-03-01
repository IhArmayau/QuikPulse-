import requests
import os
import re
from flask import current_app

def format_nigerian_number(phone):
    """
    Ensures phone number is in the format: 2348031234567
    """
    # Remove all non-numeric characters
    cleaned = re.sub(r'\D', '', str(phone))
    
    # If it starts with 0, replace with 234
    if cleaned.startswith('0') and len(cleaned) == 11:
        cleaned = '234' + cleaned[1:]
    # If it's already 234..., keep it. If it's just 803..., add 234
    elif len(cleaned) == 10:
        cleaned = '234' + cleaned
        
    return cleaned

def send_quikflo_sms(to, message, *args, **kwargs):
    token = os.getenv('BULKSMS_TOKEN')
    
    if not token or token == 'your_secret_api_token_here':
        current_app.logger.error("SMS Error: BULKSMS_TOKEN missing.")
        return False

    # Normalize the number for BestBulkSMS
    formatted_to = format_nigerian_number(to)

    # v2 API Endpoint
    url = "https://bestbulksms.com.ng/api/v2/sms/send"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    # THE FIX: 'recipients' must be a LIST [formatted_to]
    payload = {
        'sender': 'QuikFlo',
        'recipients': [formatted_to], 
        'body': message,
        'dnd_policy': 2
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code in [200, 201]:
            return True
        else:
            # This log is vital for QuikFlo's debugging
            current_app.logger.error(f"BestBulkSMS API Error: {response.status_code} - {response.text}")
            return False
            
    except Exception as e:
        current_app.logger.error(f"SMS Connection Error: {str(e)}")
        return False
