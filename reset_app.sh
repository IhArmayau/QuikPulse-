#!/bin/bash

echo "🔄 Initializing QuikFlo Grid Reset..."

# 1. Kill existing processes
echo "🛑 Stopping Flask and Redis..."
pkill -f "flask run"
pkill -f "redis-server"

# 2. Clear stale session data
echo "🧹 Clearing stale session files..."
rm -rf app/flask_session/*
echo "✨ Session cache cleared."

# 3. Restart Redis in background
echo "📡 Restarting Redis..."
redis-server --daemonize yes
sleep 2 # Give Redis a moment to breathe

# 4. Final Health Check
if redis-cli ping > /dev/null 2>&1; then
    echo "✅ Redis is ONLINE."
else
    echo "⚠️ Redis is OFFLINE. App will fallback to Filesystem mode."
fi

# 5. Launch App
echo "🚀 Launching QuikFlo..."
export FLASK_APP=run.py
export FLASK_ENV=development
flask run --host=0.0.0.0
