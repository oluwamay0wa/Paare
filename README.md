# Paáré

> *Paáré* — Yoruba for "to wipe away, to clean off"

**Paáré** is an AI-powered digital footprint discovery and removal tool. It searches the web for public mentions of your name, usernames, and email, classifies each result by legal removability, and generates ready-to-send GDPR/CCPA erasure emails and platform removal guides.

---

## Architecture & Pipeline

```text
Name / Usernames / Email / Location Filter
        ↓
  Phase 1: Discovery Engine      →  DuckDuckGo search across web, social & data brokers
        ↓
  Phase 2: AI Classifier         →  Async Gemini JSON-schema scoring & legal basis mapping
        ↓
  Phase 3: Request Generator     →  Concurrent GDPR emails, CCPA requests & removal guides
        ↓
  FastAPI + Web Dashboard        →  Interactive UI with live progress, status tracker & ZIP export
```

---

## Tech Stack

- **Backend:** Python 3.13, FastAPI, Uvicorn, SlowAPI (rate limiting)
- **Discovery:** `ddgs` (DuckDuckGo Search — zero API key required)
- **AI Engine:** Google Gemini API (`gemini-3.8-flash`) with async execution & enforced JSON Schema
- **Frontend:** Vanilla HTML, CSS, JavaScript + JSZip (client-side bulk export & LocalStorage tracking)
- **Deployment:** Render (`render.yaml` Blueprint)

---

## Project Structure

```text
Paare/
├── discovery.py          # Phase 1 — DuckDuckGo web & data broker search
├── classifier.py         # Phase 2 — Async Gemini removability classifier
├── phase3_generator.py   # Phase 3 — Concurrent removal request & guide generator
├── main.py               # FastAPI REST API + static frontend host
├── render.yaml           # Render Blueprint for one-click deployment
├── requirements.txt      # Python dependencies
├── config.example.json   # Local API key template
└── frontend/
    ├── index.html        # Main dashboard UI
    ├── styles.css        # High-contrast dark theme
    ├── app.js            # Step-by-step pipeline orchestration & ZIP export
    ├── privacy.html      # Privacy Policy (/privacy)
    └── terms.html        # Terms of Service (/terms)
```

---

## Local Setup

### 1. Clone & create a virtual environment
```bash
git clone https://github.com/oluwamay0wa/Paare.git
cd Paare
python -m venv .venv

# Windows
.venv\Scripts\activate

# Mac/Linux
source .venv/bin/activate
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure your Gemini API key
Set the `GEMINI_API_KEY` environment variable, or copy `config.example.json` to `config.json`:
```json
{
  "GEMINI_API_KEY": "your-gemini-key-here"
}
```
Get an API key at [aistudio.google.com](https://aistudio.google.com).

### 4. Start the server
```bash
uvicorn main:app --reload
```
- **Web Dashboard:** [http://localhost:8000](http://localhost:8000)
- **Interactive API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)

---

## Deploying to Render

This repository includes a `render.yaml` Blueprint:
1. Push your code to GitHub.
2. In Render, select **New → Blueprint** and connect the repository.
3. Enter your `GEMINI_API_KEY` when prompted. Render will automatically install dependencies and launch `uvicorn main:app --host 0.0.0.0 --port $PORT`.

---

## API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Web Dashboard UI |
| `GET` | `/privacy` | Privacy Policy page |
| `GET` | `/terms` | Terms of Service page |
| `GET` | `/health` | Health check |
| `POST` | `/discover` | Phase 1 — Discover public URLs |
| `POST` | `/classify` | Phase 2 — Classify URLs for removability |
| `POST` | `/generate` | Phase 3 — Generate removal emails & action guides |
| `POST` | `/scan` | Run all three phases in a single request |

---

## Removability Scale

| Score | Meaning |
| :--- | :--- |
| **HIGH** | Platform must comply (GDPR Article 17 / CCPA 1798.105 applies, or user's own account) |
| **MEDIUM** | Likely removable via platform reporting tools or ToS discretion |
| **LOW** | Difficult third-party or data broker listings requiring manual opt-outs |
| **NONE** | Protected speech, journalism, or public records — cannot be legally forced down |

---

## Author

**Oluwamayowa** — Computer Science, Covenant University, Nigeria  
GitHub: [@oluwamay0wa](https://github.com/oluwamay0wa)