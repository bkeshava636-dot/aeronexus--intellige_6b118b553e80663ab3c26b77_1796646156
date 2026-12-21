# AeroNexus Environment Variables

Copy `.env.example` to `.env` in the repository root and fill in your local credentials.
**Never commit `.env` or any real API keys, tokens, or passwords.**

## Variable Reference

| Variable | Owner | Purpose | Default / Example |
|---|---|---|---|
| `FLASK_SECRET_KEY` | M4 | Flask session signing key | `""` |
| `DATABASE_URL` | M3 | SQLAlchemy database URI | `sqlite:///aeronexus_local.db` |
| `GROQ_API_KEY` | M1 | Groq API key from [console.groq.com/keys](https://console.groq.com/keys) | `""` |
| `GROQ_BASE_URL` | M1 | Groq OpenAI-compatible base URL | `https://api.groq.com/openai/v1` |
| `GROQ_PRIMARY_MODEL` | M1 | Primary Groq model ID | `openai/gpt-oss-120b` |
| `GROQ_FALLBACK_MODEL` | M1 | Single fallback model ID | `qwen/qwen3.8-27b` |
| `GROQ_FALLBACK_MODELS` | M1 | Ordered comma-separated fallback list | `qwen/qwen3.8-27b,openai/gpt-oss-20b` |
| `GROQ_TIMEOUT_SECONDS` | M1 | HTTP timeout for Groq requests | `20` |
| `AVIATION_PROVIDER` | M1 | Aviation adapter (`mock` or `aviationstack`) | `mock` |
| `AVIATION_API_KEY` | M1 | AviationStack API key | `""` |
| `AVIATION_BASE_URL` | M1 | AviationStack base URL | `https://api.aviationstack.com/v1` |
| `AVIATION_TIMEOUT_SECONDS` | M1 | HTTP timeout for aviation requests | `10` |
| `WEATHER_PROVIDER` | M1 | Weather adapter (`mock`, `openmeteo`, `openweathermap`) | `mock` |
| `WEATHER_API_KEY` | M1 | OpenWeatherMap API key (not needed for `openmeteo`) | `""` |
| `WEATHER_BASE_URL` | M1 | OpenWeatherMap base URL | `https://api.openweathermap.org/data/2.5` |
| `WEATHER_TIMEOUT_SECONDS` | M1 | HTTP timeout for weather requests | `10` |
| `OPENSKY_CLIENT_ID` | M1/M3 | OpenSky OAuth2 client ID | `""` |
| `OPENSKY_CLIENT_SECRET` | M1/M3 | OpenSky OAuth2 client secret | `""` |
| `OPENSKY_TOKEN_URL` | M1/M3 | OpenSky OAuth2 token endpoint | `https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token` |
| `OPENSKY_BASE_URL` | M1/M3 | OpenSky REST API base URL | `https://opensky-network.org/api` |
| `OPENSKY_TIMEOUT_SECONDS` | M1/M3 | HTTP timeout for OpenSky requests | `10` |
| `TWILIO_ACCOUNT_SID` | M1/M5 | Twilio Account SID from [console.twilio.com](https://console.twilio.com/) | `""` |
| `TWILIO_AUTH_TOKEN` | M1/M5 | Twilio Auth Token | `""` |
| `TWILIO_WHATSAPP_FROM` | M1/M5 | Twilio WhatsApp sender (sandbox default) | `whatsapp:+14155238886` |
| `TWILIO_SANDBOX_MODE` | M1/M5 | Enforce approved test recipients when `true` | `true` |
| `TWILIO_APPROVED_RECIPIENTS` | M1/M5 | Comma-separated approved test numbers | `""` |
| `TWILIO_TIMEOUT_SECONDS` | M1/M5 | HTTP timeout for Twilio requests | `10` |
| `PUBLIC_BASE_URL` | M6 | Public Ngrok/base URL for QR/rebooking links | `""` |
| `NGROK_AUTHTOKEN` | M6 | Local Ngrok authentication token | `""` |

## Quick Verification

```powershell
.\.venv\Scripts\python.exe scripts\verify_providers.py
```

Without credentials in `.env`, all providers run safely in `mock` mode.

---

## Development Environment Setup (M2 — Task 1.3.3)

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS / Linux (Bash/Zsh)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

### Run M2 Local UI Preview (Mock Mode Only)
> `scripts/m2_preview.py` is a temporary **M2 frontend preview harness** serving Jinja2 templates and `app/static/mock/*.json` fixtures. It is **NOT** M4's production Flask backend.

```powershell
python scripts/m2_preview.py
```
Then open `http://127.0.0.1:5000`.

### Run M2 Template & Contract Validation Tests
```powershell
python -m pytest tests/unit/test_m2_templates.py -v
# or standalone without pytest:
python tests/unit/test_m2_templates.py
```
