# Local Ollama Chat

A private, localhost-only chat application with account login, persistent conversation history, and streamed responses from a locally running Ollama server. The web UI loads its CSS and JavaScript from this project; it does not use CDNs, hosted fonts, cloud APIs, or API keys.

## Requirements

- Python 3.10 or newer
- Ollama installed locally
- At least one model pulled into Ollama

## Run locally

Open a terminal in the `local_ollama_chatbot` directory. Start Ollama in one terminal:

```powershell
ollama serve
```

In another terminal, create and activate a virtual environment, install dependencies, and start FastAPI:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

If PowerShell prevents activation, use the venv interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Optionally pull a local Ollama model before opening the app:

```powershell
ollama pull llama3.2
```

Then visit <http://127.0.0.1:8000>. The SQLite database is created as `chatbot.db` in this project folder. Use a unique local username and a password of at least eight characters.

## Offline behavior

The application backend and browser assets are served from `127.0.0.1`. Chat requests go only to `http://127.0.0.1:11434`, Ollama's local API. The Ollama model must already be installed; package installation and model pulling require network access only if those dependencies are not already present.

## Security notes

Passwords are stored as PBKDF2-HMAC-SHA256 hashes with random 16-byte salts and 100,000 iterations. Login sessions are random bearer tokens and expire after seven days. Conversation queries are scoped to the authenticated user.
