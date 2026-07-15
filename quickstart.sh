#!/bin/bash
# Quick Start Script for Cradle AI
# Run this script to get everything running locally in ~2 minutes

set -e

echo "🚀 Cradle AI — Quick Start"
echo "========================="
echo ""

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "❌ Python3 not found. Please install Python 3.10+"
    exit 1
fi

echo "✅ Python3 found: $(python3 --version)"
echo ""

# Backend
echo "📦 Setting up Backend..."
cd backend

if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "✅ Virtual environment created"
fi

source venv/bin/activate
pip install -q -r requirements.txt
echo "✅ Dependencies installed"

if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "⚠️  Created .env — IMPORTANT: Set your API keys!"
    echo ""
    echo "Edit backend/.env and add:"
    echo "  GEMINI_API_KEY=your_key_here"
    echo "  OPENAI_API_KEY=your_key_here"
    echo ""
fi

echo ""
echo "🎒 Backend ready!"
echo "   Start with: cd backend && source venv/bin/activate && python app/main.py"
echo ""

# Frontend
cd ../frontend
echo "🎨 Frontend ready!"
echo "   Start with: cd frontend && python -m http.server 8001"
echo ""

echo "📋 Next steps:"
echo "   1. Set API keys in backend/.env"
echo "   2. In Terminal 1: cd backend && source venv/bin/activate && python app/main.py"
echo "   3. In Terminal 2: cd frontend && python -m http.server 8001"
echo "   4. Visit http://localhost:8001"
echo ""

echo "🎉 Ready to hack!"
