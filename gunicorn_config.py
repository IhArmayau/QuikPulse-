import multiprocessing
import os

# 1. Bind to the port Render provides
port = os.getenv("PORT", "5000")
bind = f"0.0.0.0:{port}"

# 2. Worker Calculation (The scaling engine)
# Formula: (2 x cores) + 1. For Render's standard instances, 
# this usually results in 3-5 workers.
workers = multiprocessing.cpu_count() * 2 + 1

# 3. Threads (Handle concurrency within each worker)
# This allows each worker to handle multiple requests at once.
threads = 2

# 4. Performance & Stability
timeout = 120        # Prevent worker timeouts during heavy DB queries
keepalive = 5        # Keeps connections open for faster subsequent requests
max_requests = 1000  # Restarts workers periodically to prevent memory leaks
max_requests_jitter = 50
