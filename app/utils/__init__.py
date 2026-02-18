import cloudinary
import cloudinary.uploader
from flask import current_app

def upload_to_cloudinary(file, folder="quikflo/receipts"):
    try:
        upload_result = cloudinary.uploader.upload(
            file,
            folder=folder,
            resource_type="auto"
        )
        return upload_result.get("secure_url")
    except Exception as e:
        current_app.logger.error(f"Cloudinary Upload Error: {str(e)}")
        return None
