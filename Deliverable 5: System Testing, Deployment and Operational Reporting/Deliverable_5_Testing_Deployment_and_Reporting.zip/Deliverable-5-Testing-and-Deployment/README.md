# Deliverable 5 — System Testing, Deployment & Operational Reporting

All Deliverable 5 deployment configuration, end-to-end integration tests, and operational reporting documentation live in the unified AeroNexus codebase:

- **Deployment & WSGI Entrypoint (M6):** [`wsgi.py`](../wsgi.py), [`docs/DEPLOYMENT.md`](../docs/DEPLOYMENT.md), [`docs/GIT_WORKFLOW.md`](../docs/GIT_WORKFLOW.md), [`scripts/init_db.py`](../scripts/init_db.py)
- **End-to-End Integration Tests (M6):** [`tests/integration/test_e2e_workflows.py`](../tests/integration/test_e2e_workflows.py) (covers authentication, HYD/BOM/VTZ selection, disruption & simulation isolation, six-agent pipeline, Groq fallback, WhatsApp/QR routes, and JSON/CSV audit exports)
- **Audit Export Endpoints:** `GET /api/v1/reports/summary` and `GET /api/v1/reports/export?format=csv|json` in [`app/routes/api.py`](../app/routes/api.py)
