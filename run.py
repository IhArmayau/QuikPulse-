import os
from app.app import create_app

# Initialize the Flask application
app = create_app()

if __name__ == "__main__":
    # Render and other PaaS providers provide the port via an environment variable.
    # We default to 5000 for local development.
    port = int(os.environ.get("PORT", 5000))
    
    # host="0.0.0.0" is required for the application to be reachable 
    # from outside the container/host.
    app.run(host="0.0.0.0", port=port)
