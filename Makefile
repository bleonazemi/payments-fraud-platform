.PHONY: up down psql reset

up:
	docker compose up -d --wait

down:
	docker compose down

psql:
	docker compose exec postgres psql -U bank -d core_banking

reset:
	docker compose down -v