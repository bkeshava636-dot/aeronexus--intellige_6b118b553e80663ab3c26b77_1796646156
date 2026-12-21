# AeroNexus Git Workflow (M6 Coordinator Guide)

- **Default branch:** `main` (protected by PR review; never commit or force-push directly to `main`).
- **Feature branches:** Create one branch per task or tightly scoped task group (e.g., `feature/2.1-database-models`, `feature/d5-integration-testing-deployment`).
- **Staging:** Stage only task-owned files (`git add <files>`). Never commit `.env`, `.venv/`, local `*.db` files, or secrets.
- **Commits:** Use conventional commit messages (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `test(scope): ...`).
- **Pull Requests:** Target `main`, include summary, files changed, test commands/results, and mock/live status, and request M6 + affected module-owner review before merging.
