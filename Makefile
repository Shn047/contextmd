# Run from the repository root. Node comes from .nvmrc: run `nvm use` first.
WEB := npm --prefix apps/web
API := uv run uvicorn --app-dir apps/api app.main:app --host 127.0.0.1 --port 8000

.PHONY: setup tokenizer fixtures api web dev check e2e benchmark offline-check

setup:            ## install exact locked dependencies
	@node -e 'const [a,b]=process.versions.node.split(".").map(Number); if (a<22||(a===22&&b<13)) {console.error("Node "+process.versions.node+" is too old: run nvm use"); process.exit(1)}'
	uv sync --locked
	$(WEB) ci
	$(MAKE) tokenizer

tokenizer:        ## download the cl100k_base vocabulary once (needs internet); conversion never does
	cd apps/api && uv run python -m app.core.tokens

fixtures:         ## generate the synthetic test documents
	uv run python -m tests.fixtures.generate

api:              ## FastAPI on 127.0.0.1:8000
	$(API) --reload

web:              ## Vite on 127.0.0.1:5173 (forwards /api to the API)
	$(WEB) run dev

dev: fixtures     ## both services; open http://127.0.0.1:5173
	$(MAKE) -j2 api web

check:            ## backend tests, frontend lint, type check and production build
	uv run pytest -q
	$(WEB) run lint
	$(WEB) run build

e2e: fixtures     ## browser tests against the real services
	cd apps/web && npx playwright test

benchmark:        ## ContextMD vs pypdf and MarkItDown, network blocked; writes benchmarks/results/
	CONTEXTMD_BLOCK_NETWORK=1 uv run --group bench python -m benchmarks.run

offline-check:    ## run the API with all non-local network access blocked (then use the app as usual)
	CONTEXTMD_BLOCK_NETWORK=1 $(API)
