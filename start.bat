@echo off
REM No Docker? Run this (needs Python 3.10+, Node 18+, and MongoDB running on localhost).
cd /d %~dp0frontend
call npm install --silent
call npm run build
cd ..\backend
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -q -r requirements.txt
echo Open http://localhost:8000
uvicorn app.main:app --port 8000
