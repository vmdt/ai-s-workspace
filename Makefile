# Commands for the whole project. Works with GNU Make 3.81, which macOS ships.
SHELL := /bin/bash
.PHONY: setup db dev seed api-types check check-be check-be-tests check-fe

# Takes Node 24 from nvm when it is installed. Otherwise `node` must already be version 24.
FE := cd fe && nvm_sh="$${NVM_DIR:-$$HOME/.nvm}/nvm.sh" && \
	if [ -s "$$nvm_sh" ]; then . "$$nvm_sh" && nvm use >/dev/null; fi &&
BE := cd be &&

# Installs both parts and the test browser. Creates a missing .env, never changes one.
setup:
	@for part in fe be; do [ -e $$part/.env ] || cp $$part/.env.example $$part/.env || exit 1; done
	$(BE) uv sync --locked
	@$(FE) npm ci && npx playwright install chromium

# Starts Postgres and applies migrations.
db:
	docker compose up -d --wait
	$(BE) uv run alembic upgrade head

# Runs the backend, the worker and the frontend. When one stops, so do the others.
dev:
	@trap 'kill $$(jobs -p) 2>/dev/null; wait' EXIT; trap 'exit 130' INT TERM; \
	($(BE) exec uv run python -m app --reload) & \
	($(BE) exec uv run python -m app.worker) & \
	($(FE) exec npm run dev) & \
	while [ $$(jobs -pr | wc -l) -eq 3 ]; do sleep 1; done; exit 1

# Recreates the sample accounts and prints their passwords.
seed:
	@$(BE) uv run python -m app.cli seed

# Run after changing the API: updates both files that describe it.
api-types:
	$(BE) uv run python -m app.cli export-openapi
	@$(FE) npm run api-types

# The final check. Independent parts run at the same time. The browser tests come last, because
# they share a database with the backend tests.
check:
	docker compose up -d --wait
	@$(MAKE) -j3 check-be check-be-tests check-fe
	@$(FE) npm run test:e2e

check-be:
	$(BE) uv run ruff check && uv run ruff format --check && uv run mypy && \
		uv run python -m app.cli export-openapi --check

check-be-tests:
	$(BE) uv run pytest -q

check-fe:
	@$(FE) npm run api-types:check && npm run typecheck && npm run lint && npm test
