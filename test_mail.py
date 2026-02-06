import smtplib
from email.message import EmailMessage

# Configuration
EMAIL_ADDR = "habibuarmayau@gmail.com"
# ENSURE NO SPACES IN THE STRING BELOW
APP_PASS = "jullqvcozvbxomqx" 

msg = EmailMessage()
msg.set_content("QuikFlo System Check: SMTP Link Established.")
msg['Subject'] = 'QuikFlo Uplink Test'
msg['From'] = EMAIL_ADDR
msg['To'] = EMAIL_ADDR

try:
    print(f"Connecting to Google SMTP as {EMAIL_ADDR}...")
    with smtplib.SMTP('smtp.gmail.com', 587) as server:
        server.starttls() # Secure the connection
        server.login(EMAIL_ADDR, APP_PASS)
        server.send_message(msg)
    print("✅ SUCCESS: Email dispatched! Check your inbox (and spam folder).")
except Exception as e:
    print(f"❌ FAILED: {e}")
