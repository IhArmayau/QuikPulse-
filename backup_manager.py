import os
import subprocess
from datetime import datetime

# --- CONFIGURATION ---
# In Termux: export DATABASE_URL="your_render_external_url"
# In Render: This is set automatically
DB_URL = os.environ.get('DATABASE_URL')

# Path where backups will be stored on your phone
BACKUP_DIR = os.path.expanduser("~/quikflo/backups")
MAX_BACKUPS = 7  # Keep only the last 7 backups to save space

def run_backup():
    if not DB_URL:
        print("❌ Error: DATABASE_URL not found.")
        print("💡 Hint: Run 'export DATABASE_URL=\"your_url_here\"' in Termux first.")
        return

    # 1. Ensure backup directory exists
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
        print(f"📁 Created backup folder: {BACKUP_DIR}")

    # 2. Prepare filenames
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"QuikFlo_Pulse_{timestamp}.sql"
    filepath = os.path.join(BACKUP_DIR, filename)

    try:
        # 3. Professional PostgreSQL Dump
        print(f"📡 Connecting to Render and extracting data...")
        # -x and -O make the file clean so it can be restored to any database
        command = f"pg_dump \"{DB_URL}\" -x -O > {filepath}"
        
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        
        if result.returncode == 0:
            print(f"✅ SUCCESS: Backup saved to {filepath}")
            print(f"💾 Size: {os.path.getsize(filepath) / 1024:.2f} KB")
            
            # 4. Clean up old backups (Rotation)
            rotate_backups()
            
            # 5. Reminder for Google Drive
            print("\n💡 Tip: Run 'cp ~/quikflo/backups/*.sql /sdcard/Download/'")
            print("   then upload to Google Drive from your phone.")
        else:
            print(f"❌ Dump Failed: {result.stderr}")

    except Exception as e:
        print(f"❌ Backup process failed: {e}")

def rotate_backups():
    """Keeps only the newest MAX_BACKUPS files"""
    files = [os.path.join(BACKUP_DIR, f) for f in os.listdir(BACKUP_DIR) if f.endswith('.sql')]
    files.sort(key=os.path.getmtime)
    
    if len(files) > MAX_BACKUPS:
        for i in range(len(files) - MAX_BACKUPS):
            os.remove(files[i])
            print(f"🗑️ Deleted old backup: {os.path.basename(files[i])}")

if __name__ == "__main__":
    run_backup()
