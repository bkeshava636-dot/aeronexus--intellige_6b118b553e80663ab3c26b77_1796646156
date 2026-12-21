# AeroNexus External Providers and Groq Model Evaluation (Tasks 1.1 & 1.2)

**Owner:** M1 (`gprupikareddy`)  
**Status:** Live verification passed for Groq, AviationStack, OpenWeatherMap, and OpenSky OAuth2; Twilio Sandbox configured (`configured_live_ready`).

---

## 1. External Provider Inventory (Task 1.1)

| Service | Adapter Module | Default Mode | Live Auth Requirement | Verified Status |
|---|---|---|---|---|
| **Groq** | `app/services/providers/groq_client.py` | `mock` when `GROQ_API_KEY` empty | `GROQ_API_KEY` Bearer token | **Live verified** |
| **Aviation** | `app/services/providers/aviation_client.py` | `mock` (`AVIATION_PROVIDER=mock`) | `AVIATION_API_KEY` (`aviationstack`) | **Live verified** (`aviationstack`) |
| **Weather** | `app/services/providers/weather_client.py` | `mock` (`WEATHER_PROVIDER=mock`) | None for `openmeteo`; `WEATHER_API_KEY` for `openweathermap` | **Live verified** (`openweathermap`) |
| **OpenSky** | `app/services/providers/opensky_client.py` | `mock` when OAuth2 creds empty | `OPENSKY_CLIENT_ID` + `OPENSKY_CLIENT_SECRET` | **Live verified** (OAuth2 + `/states/all`) |
| **Twilio WhatsApp** | `app/services/providers/twilio_client.py` | `mock` when SID/token empty | `TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN` | **Configured live-ready** (Sandbox + 1 approved recipient) |

### Credential Setup Checklist (Account Owner Actions)
1. **Groq (1.1.1):** Sign in at `https://console.groq.com/keys`, create an API key, and set `GROQ_API_KEY` in local `.env`.
2. **Aviation & Weather (1.1.2):** Set `AVIATION_PROVIDER=aviationstack` + `AVIATION_API_KEY`, and `WEATHER_PROVIDER=openweathermap` + `WEATHER_API_KEY` (or `openmeteo` keyless).
3. **OpenSky & Twilio (1.1.3):** Set OpenSky OAuth2 client credentials (`OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET`), and configure Twilio WhatsApp Sandbox (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_APPROVED_RECIPIENTS`).

---

## 2. Groq Model Evaluation (Task 1.2.1)

Live inspection of `GET https://api.groq.com/openai/v1/models` showed that legacy Llama 3.x IDs (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `llama3-70b-8192`) are no longer active (returning HTTP 404/400). Active Groq models evaluated and verified with `json_mode=True`:

| Role | Model ID | Speed / Latency | Structured JSON & Reasoning Suitability | Status |
|---|---|---|---|---|
| **Primary** | `openai/gpt-oss-120b` | Fast (120B on Groq LPU) | Strong reasoning and reliable structured JSON for Resolution Agent (use `max_tokens >= 256` to allow reasoning + JSON) | **Active & Live Verified** |
| **Fallback 1** | `qwen/qwen3.8-27b` | Very fast | Strong instruction following and clean JSON output | **Active & Live Verified** |
| **Fallback 2** | `openai/gpt-oss-20b` | Ultra-low latency | Lightweight fast fallback during rate limits or timeouts | **Active & Live Verified** |

---

## 3. Primary and Fallback Configuration (Task 1.2.2)

Configured in `app/config.py` and `.env.example`:
- `GROQ_PRIMARY_MODEL=openai/gpt-oss-120b`
- `GROQ_FALLBACK_MODELS=qwen/qwen3.8-27b,openai/gpt-oss-20b`

`GroqClient.generate_structured()` attempts each model in order and falls back on:
- HTTP `429` (rate limit)
- HTTP `5xx` (server errors) and `400`/`404` (e.g., deprecated/unavailable model ID)
- Request timeouts and network errors
- Malformed responses or invalid JSON when `json_mode=True`

Authentication failures (`401`/`403`) fail fast with `GROQ_AUTH_ERROR` without retrying.
