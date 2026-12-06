.PHONY: run dev test test-backend test-frontend lint showcase clean

run:
	./run.sh

dev:
	@echo "Starting backend (8000) and Vite dev server (5173)..."
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000) & \
	(cd frontend && npm run dev) & \
	wait

test: test-backend test-frontend

test-backend:
	cd backend && uv run pytest -v

test-frontend:
	cd frontend && npm run typecheck && npm run build

lint:
	cd backend && uv run ruff check app tests

showcase:
	cd backend && uv run python ../scripts/capture_showcase.py

clean:
	rm -rf backend/.pytest_cache backend/.ruff_cache frontend/dist
