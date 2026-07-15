#!/bin/bash
# Quick start script for backend

# Create virtual environment
python3 -m venv venv

# Activate
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy .env from example
cp .env.example .env

echo "Backend setup complete!"
echo "To start: source venv/bin/activate && python app/main.py"
