#!/bin/bash
# Quick start script for backend

# Create virtual environment
python3 -m venv venv

# Activate
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy .env from example (skip if it already exists, to avoid wiping saved keys)
if [ ! -f ".env" ]; then
    cp .env.example .env
fi

echo "Backend setup complete!"
echo "To start: source venv/bin/activate && python app/main.py"
