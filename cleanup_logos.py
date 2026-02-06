import os
from app import create_app
from app.models import db, Organization

def cleanup_orphaned_logos():
    app = create_app()
    with app.app_context():
        # 1. Get all logo filenames currently in the database
        active_logos = db.session.query(Organization.logo_path).filter(Organization.logo_path != None).all()
        active_logo_set = {logo[0] for logo in active_logos}

        # 2. Define the path to your logos folder
        logo_folder = os.path.join(app.root_path, 'static/uploads/logos')
        
        if not os.path.exists(logo_folder):
            print("Logo folder does not exist.")
            return

        # 3. Scan the folder and delete files not in the active set
        deleted_count = 0
        for filename in os.listdir(logo_folder):
            if filename not in active_logo_set:
                file_path = os.path.join(logo_folder, filename)
                try:
                    os.remove(file_path)
                    print(f"Deleted orphaned logo: {filename}")
                    deleted_count += 1
                except Exception as e:
                    print(f"Error deleting {filename}: {e}")
        
        print(f"Cleanup complete. Total files removed: {deleted_count}")

if __name__ == "__main__":
    cleanup_orphaned_logos()
