"""M2 Validation Tests — docs, boundaries, mock contracts, assets, and templates.

Runs with pytest (or `python tests/unit/test_m2_templates.py` standalone).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = ROOT / "app" / "templates"
STATIC_DIR = ROOT / "app" / "static"
MOCK_DIR = STATIC_DIR / "mock"

REQUIRED_DOCS = [
    "docs/ARCHITECTURE.md",
    "docs/AGENT_STATE.md",
    "docs/ENVIRONMENT.md",
    "docs/API_CONTRACTS.md",
    ".env.example",
    ".gitignore",
    "requirements.txt",
    "README.md",
]

REQUIRED_TEMPLATES = [
    "base.html",
    "components/macros.html",
    "dashboard.html",
    "flights.html",
    "passengers.html",
    "gates.html",
    "baggage.html",
    "crew.html",
    "simulation.html",
    "pipeline.html",
    "recovery.html",
    "reports.html",
]

DOCUMENTED_ROUTES = {
    "/",
    "/flights",
    "/passengers",
    "/gates",
    "/baggage",
    "/crew",
    "/simulation",
    "/pipeline",
    "/recovery",
    "/reports",
}

FORBIDDEN_OWNERSHIP_DIRS = [
    "app/models",
    "app/routes",
    "app/services/disruption",
    "app/services/telemetry",
    "app/services/providers",
    "app/services/agents",
    "app/services/messaging",
]

CANONICAL_AGENT_STATE_FIELDS = {
    "request_id",
    "airport_code",
    "flight",
    "airport_context",
    "disruption",
    "flight_delay_findings",
    "passenger_findings",
    "gate_findings",
    "baggage_findings",
    "crew_findings",
    "recovery_plan",
    "notifications",
    "errors",
    "data_sources",
    "execution_status",
    "agent_statuses",
    "started_at_utc",
    "updated_at_utc",
    "completed_at_utc",
}

SECRET_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{16,}"),
    re.compile(r"AC[a-f0-9]{32}"),
    re.compile(r"SK[a-f0-9]{32}"),
    re.compile(r"-----BEGIN (RSA |EC )?PRIVATE KEY-----"),
]


def test_required_docs_and_env_exist():
    for rel in REQUIRED_DOCS:
        assert (ROOT / rel).is_file(), f"Missing required M2 file: {rel}"


def test_env_example_has_no_secret_values():
    content = (ROOT / ".env.example").read_text(encoding="utf-8")
    secret_keys = [
        "FLASK_SECRET_KEY",
        "GROQ_API_KEY",
        "AVIATION_API_KEY",
        "WEATHER_API_KEY",
        "OPENSKY_CLIENT_ID",
        "OPENSKY_CLIENT_SECRET",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "NGROK_AUTHTOKEN",
    ]
    for key in secret_keys:
        match = re.search(rf"^{key}=(.*)$", content, re.MULTILINE)
        assert match is not None, f"Missing {key} in .env.example"
        assert match.group(1).strip() == "", f"{key} must be empty in .env.example"


def test_strict_ownership_boundaries():
    # In the integrated repository, teammate-owned backend directories (M1/M3/M4/M5)
    # are expected to exist alongside M2's UI. Verify M2 asset directories stay free
    # of Python backend modules and that .env is ignored and not tracked in Git.
    import subprocess

    for owned_dir in (TEMPLATES_DIR, STATIC_DIR):
        py_files = list(owned_dir.rglob("*.py"))
        assert not py_files, f"M2 asset directory {owned_dir} must not contain Python modules: {py_files}"
    gitignore_text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore_text, ".env must be listed in .gitignore"
    tracked = subprocess.run(
        ["git", "ls-files", ".env"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert tracked.stdout.strip() == "", ".env must never be tracked/committed in Git"


def test_no_secrets_in_m2_files():
    scan_dirs = [ROOT / "docs", ROOT / "app", ROOT / "scripts", ROOT / "tests"]
    for directory in scan_dirs:
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in SECRET_PATTERNS:
                assert not pattern.search(text), f"Potential secret pattern found in {path}"


def test_templates_exist_and_nav_links_valid():
    for rel in REQUIRED_TEMPLATES:
        assert (TEMPLATES_DIR / rel).is_file(), f"Missing template: {rel}"

    href_re = re.compile(r'href="(/[^"#?]*)"')
    for tpl in TEMPLATES_DIR.rglob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        for href in href_re.findall(text):
            assert href in DOCUMENTED_ROUTES, f"Unexpected internal href '{href}' in {tpl.name}"


def test_static_js_references_exist():
    ref_re = re.compile(r"filename='([^']+)'")
    for tpl in TEMPLATES_DIR.rglob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        for asset in ref_re.findall(text):
            assert (STATIC_DIR / asset).is_file(), f"Missing static asset '{asset}' referenced by {tpl.name}"


def test_mock_fixtures_match_contracts():
    expected_files = [
        "dashboard.json",
        "flights.json",
        "passengers.json",
        "gates.json",
        "baggage.json",
        "crew.json",
        "pipeline.json",
        "reports.json",
    ]
    for name in expected_files:
        path = MOCK_DIR / name
        assert path.is_file(), f"Missing mock fixture: {name}"
        data = json.loads(path.read_text(encoding="utf-8"))
        if name == "pipeline.json":
            missing = CANONICAL_AGENT_STATE_FIELDS - set(data.keys())
            assert not missing, f"pipeline.json missing AgentState fields: {sorted(missing)}"
            assert len(data["agent_statuses"]) == 6, "Expected all 6 agents in pipeline.json"
            assert data["recovery_plan"]["is_mock"] is True, "Mock recovery plan must set is_mock=true"
        else:
            assert data.get("data_source") in {"mock", "simulated"}, f"{name} must declare mock/simulated data_source"
            assert "updated_at_utc" in data, f"{name} missing updated_at_utc"

    flights = json.loads((MOCK_DIR / "flights.json").read_text(encoding="utf-8"))
    airport_codes = {a["code"] for a in flights["airports"]}
    assert airport_codes == {"HYD", "BOM", "VTZ"}


def test_flask_preview_renders_all_routes_if_installed():
    try:
        import sys
        sys.path.insert(0, str(ROOT))
        from scripts.m2_preview import create_preview_app
    except ModuleNotFoundError:
        # Flask is not installed in this Python runtime yet; skip runtime render gracefully.
        return

    app = create_preview_app()
    client = app.test_client()
    for route in sorted(DOCUMENTED_ROUTES):
        res = client.get(route)
        assert res.status_code == 200, f"Route {route} returned {res.status_code}"
        body = res.get_data(as_text=True)
        assert "AeroNexus" in body
        assert "data-active-page=" in body

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.get_json()["data_mode"] == "mock"


if __name__ == "__main__":
    # Standalone runner when pytest is not installed
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS: {name}")
            passed += 1
    print(f"\nCompleted {passed} standalone checks.")
