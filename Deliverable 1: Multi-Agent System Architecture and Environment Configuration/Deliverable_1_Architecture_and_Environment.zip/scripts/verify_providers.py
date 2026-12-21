"""Verify configured AeroNexus external providers safely (mock or live)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_config  # noqa: E402
from app.services.providers import (  # noqa: E402
    GroqClient,
    OpenSkyClient,
    ProviderError,
    TwilioWhatsAppClient,
    create_aviation_client,
    create_weather_client,
    mask_secret,
)


def main() -> int:
    cfg = load_config()
    report = {
        "config_status": {
            "groq_key": mask_secret(cfg.groq.api_key),
            "groq_models": list(cfg.groq.ordered_models),
            "aviation_provider": cfg.aviation.provider,
            "weather_provider": cfg.weather.provider,
            "opensky_configured": cfg.opensky.is_configured,
            "twilio_configured": cfg.twilio.is_configured,
        },
        "checks": {},
    }

    try:
        groq_res = GroqClient(cfg.groq).health_check()
        report["checks"]["groq"] = {
            "data_source": groq_res.data_source,
            "model": groq_res.model,
            "attempts": groq_res.attempts,
        }
    except ProviderError as exc:
        report["checks"]["groq"] = {"data_source": "unavailable", "error": exc.to_dict()}

    av_res = create_aviation_client(cfg.aviation).get_airport_schedules("HYD")
    report["checks"]["aviation"] = {
        "data_source": av_res.data_source,
        "provider": av_res.provider,
        "count": len(av_res.data),
    }

    wx_res = create_weather_client(cfg.weather).get_airport_weather("HYD")
    report["checks"]["weather"] = {
        "data_source": wx_res.data_source,
        "provider": wx_res.provider,
    }

    try:
        os_res = OpenSkyClient(cfg.opensky).get_states_for_airport("HYD")
        report["checks"]["opensky"] = {
            "data_source": os_res.data_source,
            "count": len(os_res.data),
        }
    except ProviderError as exc:
        report["checks"]["opensky"] = {"data_source": "unavailable", "error": exc.to_dict()}

    twilio_status = "configured_live_ready" if cfg.twilio.is_configured else "mock_only"
    report["checks"]["twilio"] = {
        "status": twilio_status,
        "sandbox_mode": cfg.twilio.sandbox_mode,
        "approved_recipients_count": len(cfg.twilio.approved_recipients),
    }
    _ = TwilioWhatsAppClient(cfg.twilio)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
