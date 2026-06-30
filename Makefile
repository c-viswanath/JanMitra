SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

.PHONY: help up down nuke wait-postgres migrate migrate-down revision seed-basic seed-citizens seed embed ensure-ollama-model dev-social dev-scheme dev-grievance dev-beneficiary dev-spar dev-notification dev-audit dev-orchestrator dev-asr-tts dev-voice-gateway dev-auth services voice-demo cli-demo demo download-models eval eval-real test test-fast lint format typecheck check install logs ps psql redis-cli

help:  ## show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

up:  ## start containers, run migrations, ensure ollama model
	docker compose up -d postgres redis langfuse-db langfuse minio ollama
	$(MAKE) wait-postgres
	$(MAKE) migrate
	$(MAKE) ensure-ollama-model

down:  ## stop containers
	docker compose down

nuke:  ## stop containers AND delete all volumes (DESTRUCTIVE)
	@echo "WARNING: this removes all docker volumes (postgres data, minio buckets, ollama models)."
	docker compose down -v

wait-postgres:  ## block until postgres accepts connections
	@until docker compose exec -T postgres pg_isready -U janmitra -d janmitra; do sleep 1; done

migrate:  ## apply all alembic migrations
	uv run alembic -c db/alembic.ini upgrade head

migrate-down:  ## roll back one alembic revision
	uv run alembic -c db/alembic.ini downgrade -1

revision:  ## create a new alembic revision (usage: make revision m="message")
	uv run alembic -c db/alembic.ini revision --autogenerate -m "$(m)"

seed-basic:  ## load Odisha departments, programs, eligibility rules
	uv run python -m db.seed.load_seed

seed-citizens:  ## generate 10k synthetic citizens via Ollama
	uv run python -m db.synthetic.generate_citizens --count 10000 --seed 42

seed:  ## full seed pipeline (basic + embed + citizens)
	$(MAKE) seed-basic embed seed-citizens

seed-demo:  ## seed 50 demo grievances for dashboard demos
	uv run --env-file .env python -m db.seed.demo_grievances

embed:  ## compute embeddings for programs
	uv run python -m db.seed.embed_programs

ensure-ollama-model:  ## pull qwen2.5:7b if not already present
	docker compose exec -T ollama ollama list | grep -q '^qwen2.5:7b' || docker compose exec -T ollama ollama pull qwen2.5:7b

dev-social:  ## run social-registry-service locally (hot-reload)
	uv run uvicorn services.social_registry.main:app --host 0.0.0.0 --port 8001 --reload

dev-scheme:  ## run scheme-service locally (hot-reload)
	uv run uvicorn services.scheme.main:app --host 0.0.0.0 --port 8002 --reload

dev-grievance:  ## run grievance-service locally (hot-reload)
	uv run uvicorn services.grievance.main:app --host 0.0.0.0 --port 8003 --reload

dev-beneficiary:  ## run beneficiary-registry-service locally (hot-reload)
	uv run --env-file .env uvicorn services.beneficiary_registry.main:app --reload --port 8004

dev-spar:  ## run spar-service locally (hot-reload)
	uv run --env-file .env uvicorn services.spar.main:app --reload --port 8005

dev-notification:  ## run notification-service locally (hot-reload)
	uv run --env-file .env uvicorn services.notification.main:app --reload --port 8006

dev-audit:  ## run audit-service locally (hot-reload)
	uv run --env-file .env uvicorn services.audit.main:app --reload --port 8007

dev-orchestrator:  ## run orchestrator locally (hot-reload)
	uv run --env-file .env uvicorn services.orchestrator.main:app --reload --port 8000

dev-asr-tts:  ## run asr-tts-service locally (hot-reload)
	uv run --env-file .env uvicorn services.asr_tts.main:app --reload --port 8008

dev-voice-gateway:  ## run voice-gateway locally (hot-reload)
	uv run --env-file .env uvicorn services.voice_gateway.main:app --reload --port 8009

dev-auth:  ## run auth-service locally (hot-reload)
	uv run --env-file .env uvicorn services.auth.main:app --reload --port 8010

services:  ## run all 11 services in parallel (background)
	$(MAKE) -j11 dev-social dev-scheme dev-grievance dev-beneficiary dev-spar dev-notification dev-audit dev-orchestrator dev-asr-tts dev-voice-gateway dev-auth

voice-demo:  ## open the voice web-demo UI in the default browser
	open http://localhost:8009/voice/web-demo

cli-demo:  ## run the orchestrator CLI one-shot conversation (no infra setup)
	uv run --env-file .env python -m services.orchestrator.cli demo

eval:  ## run the 50-scenario eval suite (FakeLLMClient, deterministic)
	uv run --env-file .env python -m tests.eval.run_eval

eval-real:  ## run the eval suite with real Anthropic LLM (requires ANTHROPIC_API_KEY)
	uv run --env-file .env python -m tests.eval.run_eval --real

test:  ## run all tests
	uv run pytest -v

test-fast:  ## run tests excluding the 'slow' marker
	uv run pytest -v -m "not slow"

lint:  ## ruff check + format check
	uv run ruff check . && uv run ruff format --check .

format:  ## ruff fix + format
	uv run ruff check --fix . && uv run ruff format .

typecheck:  ## mypy on shared + services + db
	uv run mypy shared services db

check:  ## lint + typecheck + test
	$(MAKE) lint typecheck test

install:  ## uv sync with all extras
	uv sync --all-extras

logs:  ## tail docker compose logs
	docker compose logs -f

ps:  ## list compose services
	docker compose ps

psql:  ## open a psql shell on the janmitra db
	docker compose exec postgres psql -U janmitra -d janmitra

redis-cli:  ## open redis-cli inside the redis container
	docker compose exec redis redis-cli

download-models:  ## download OSS models: Ollama qwen2.5:7b + Piper TTS voices (idempotent)
	bash scripts/download_models.sh

demo:  ## full demo bring-up: infra + migrate + seed + OSS models + ready message
	@echo '→ Bringing up infra...'
	docker compose up -d postgres redis ollama
	@echo '→ Migrations...'
	$(MAKE) migrate
	@echo '→ Seeding...'
	$(MAKE) seed
	uv run --env-file .env python -m db.seed.officers
	uv run --env-file .env python -m db.seed.demo_grievances --count 50
	@echo '→ Downloading OSS models (idempotent)...'
	$(MAKE) download-models
	@echo '✓ Demo data ready. Start services: make services'
