# AeroNexus External Providers and Groq Model Evaluation (Tasks 1.1 & 1.2)

**Owner:** M1 (`gprupikareddy`)  
**Status:** Mock/adapter layer complete and unit-tested; live credentials pending account-owner `.env` setup.

---

## 1. External Provider Inventory (Task 1.1)

| Service | Adapter Module | Default Mode | Live Auth Requirement | Notes |
|---|---|---|---|---|
| **Groq** | `app/services/providers/groq_client.py` | `mock` when `GROQ_API_KEY` empty | `GROQ_API_KEY` Bearer token | Primary + ordered fallback models with JSON-mode validation |
| **Aviation** | `app/services/providers/aviation_client.py` | `mock` (`AVIATION_PROVIDER=mock`) | `AVIATION_API_KEY` (`aviationstack`) | Live provider choice pending team key; mock covers HYD, BOM, VTZ |
| **Weather** | `app/services/providers/weather_client.py` | `mock` (`WEATHER_PROVIDER=mock`) | None for `openmeteo`; `WEATHER_API_KEY` for `openweathermap` | `openmeteo` proposed as low-friction live option |
| **OpenSky** | `app/services/providers/opensky_client.py` | `mock` when OAuth2 creds empty | `OPENSKY_CLIENT_ID` + `OPENSKY_CLIENT_SECRET` | OAuth2 Client Credentials flow with in-memory token caching |
| **Twilio WhatsApp** | `app/services/providers/twilio_client.py` | `mock` when SID/token empty | `TWILIO_ACCOUNT_SID` + `TWILIO_AUTH_TOKEN` | Enforces `TWILIO_SANDBOX_MODE=true` + `TWILIO_APPROVED_RECIPIENTS` |

### Credential Setup Checklist (Account Owner Actions)
1. **Groq (1.1.1):** Sign in at `https://console.groq.com/keys`, create an API key, and set `GROQ_API_KEY` in local `.env`.
2. **Aviation & Weather (1.1.2):** Obtain an AviationStack key (or keep `AVIATION_PROVIDER=mock`), and set `WEATHER_PROVIDER=openmeteo` (keyless) or `WEATHER_PROVIDER=openweathermap` with `WEATHER_API_KEY`.
3. **OpenSky & Twilio (1.1.3):** Create OpenSky OAuth2 client credentials (`OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET`), and configure Twilio WhatsApp Sandbox (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_APPROVED_RECIPIENTS`).

---

## 2. Groq Model Evaluation (Task 1.2.1)

| Role | Model ID | Context Window | Speed / Latency | Structured JSON & Reasoning Suitability | Status Note |
|---|---|---|---|---|---|
| **Primary** | `llama-3.3-70b-versatile` | 128K tokens | Fast (70B class on Groq LPU) | Strong multi-agent synthesis and reliable JSON output for Resolution Agent | Active |
| **Fallback 1** | `llama-3.1-8b-instant` | 128K tokens | Ultra-low latency | Ideal fast fallback during 70B rate limits or timeouts; simpler reasoning | Active |
| **Fallback 2** | `llama3-70b-8192` | 8,192 tokens | Fast | Legacy 70B model requested in Task 1.2.2; smaller context window | **Verify against `GET /openai/v1/models` on your Groq account** (older Llama 3 8192 IDs may be deprecated by Groq) |

---

## 3. Primary and Fallback Configuration (Task 1.2.2)

Configured in `app/config.py` and `.env.example`:
- `GROQ_PRIMARY_MODEL=llama-3.3-70b-versatile`
- `GROQ_FALLBACK_MODELS=llama-3.1-8b-instant,llama3-70b-8192`

`GroqClient.generate_structured()` attempts each model in order and falls back on:
- HTTP `429` (rate limit)
- HTTP `5xx` (server errors) and `400`/`404` (e.g., deprecated/unavailable model ID)
- Request timeouts and network errors
- Malformed responses or invalid JSON when `json_mode=True`

Authentication failures (`401`/`403`) fail fast with `GROQ_AUTH_ERROR` without retrying.
