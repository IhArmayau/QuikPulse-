#!/bin/bash

# Set the Python path so local modules are found
export PYTHONPATH=$PYTHONPATH:.

# Check if the database exists; if not, populate it
if [ ! -f "instance/quikflo.db" ]; then
    echo "First run: Populating database..."
    python3 -m populate
fi

echo "Starting Quikflo server on http://0.0.0.0:5000"
python3 run.py
