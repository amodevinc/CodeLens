.PHONY: verify
verify:
	cd backend && .venv/bin/ruff check app tests
	cd backend && .venv/bin/python -m pytest -q
	cd frontend && npm run lint && npm test && npm run build
