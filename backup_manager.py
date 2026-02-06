import os
import shutil
import boto3
from datetime import datetime
from botocore.exceptions import NoCredentialsError

# --- RENDER CONFIGURATION ---
# This path matches the 'mountPath' we will set in Render's Persistent Disk
DB_NAME = "/var/lib/data/app.db" 
BACKUP_DIR = "/var/lib/data/backups" # Storing local backups on the disk too

# --- AWS S3 CONFIGURATION (Fetched from Render Environment Variables) ---
S3_BUCKET = os.environ.get('S3_BUCKET_NAME')
AWS_ACCESS_KEY = os.environ.get('AWS_ACCESS_KEY')
AWS_SECRET_KEY = os.environ.get('AWS_SECRET_KEY')
S3_REGION = "us-east-1" # Change this if you picked a different region in AWS

def run_backup():
    # 1. Ensure backup directory exists on the persistent disk
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)

    # 2. Prepare filenames
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"QuikFlo_Backup_{timestamp}.db"
    dest_path = os.path.join(BACKUP_DIR, backup_filename)

    try:
        # 3. Create Local Snapshot on the Render Disk
        if os.path.exists(DB_NAME):
            shutil.copy2(DB_NAME, dest_path)
            print(f"✅ Local Snapshot Created: {dest_path}")
        else:
            print(f"❌ Error: Database not found at {DB_NAME}. Check your Render Disk mount path.")
            return

        # 4. Sync to Amazon S3
        if S3_BUCKET and AWS_ACCESS_KEY and AWS_SECRET_KEY:
            sync_to_external(dest_path, backup_filename)
        else:
            print("⚠️ External sync skipped: Missing AWS credentials in Render Environment.")

    except Exception as e:
        print(f"❌ Backup process failed: {e}")

def sync_to_external(file_path, file_name):
    try:
        s3 = boto3.client(
            's3',
            aws_access_key_id=AWS_ACCESS_KEY,
            aws_secret_access_key=AWS_SECRET_KEY,
            region_name=S3_REGION
        )
        # Uploads to a folder named 'backups' inside your S3 bucket
        s3.upload_file(file_path, S3_BUCKET, f"backups/{file_name}")
        print(f"🚀 Off-site Backup Successful: {S3_BUCKET}/backups/{file_name}")
    except Exception as e:
        print(f"❌ S3 Upload Failed: {e}")

if __name__ == "__main__":
    run_backup()
