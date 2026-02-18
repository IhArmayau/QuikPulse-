# ~/quikflo/app/utils/email_service.py
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from flask import current_app

def send_quikflo_email(to_email, subject, html_content):
    """Sends professional HTML emails via Gmail SMTP."""
    sender_email = os.getenv('MAIL_DEFAULT_SENDER')
    password = os.getenv('MAIL_PASSWORD')
    
    if not sender_email or not password:
        current_app.logger.warning("Email not sent: Credentials missing in .env")
        return False

    msg = MIMEMultipart()
    msg['From'] = f"QuikFlo Admin <{sender_email}>"
    msg['To'] = to_email
    msg['Subject'] = subject

    msg.attach(MIMEText(html_content, 'html'))

    try:
        # Using Gmail's SMTP settings
        server_host = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
        server_port = int(os.getenv('MAIL_PORT', 587))
        
        with smtplib.SMTP(server_host, server_port) as server:
            server.starttls()
            server.login(sender_email, password)
            server.send_message(msg)
        return True
    except Exception as e:
        current_app.logger.error(f"SMTP Error: {str(e)}")
        return False
