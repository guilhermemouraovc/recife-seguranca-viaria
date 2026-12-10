# Atalhos da solução Antecipa Recife. Cada alvo é um comando do Docker Compose; no Windows sem make,
# o README traz o comando equivalente de cada um. Antes do primeiro uso: cp .env.example .env
.DEFAULT_GOAL := help
.PHONY: help up down logs reset ps test verify train check

COMPOSE ?= docker compose
PYTHON ?= python3

help: ## lista os alvos
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-7s %s\n", $$1, $$2}'

up: ## monta as imagens e sobe a solução inteira em segundo plano
	$(COMPOSE) up --build -d

down: ## derruba os containers, mantendo os volumes (banco, MLflow e logs do Airflow)
	$(COMPOSE) down

logs: ## acompanha os logs de todos os serviços (Ctrl+C para sair)
	$(COMPOSE) logs -f --tail 50

# ATENÇÃO: apaga os volumes, ou seja, o banco (dados, scores e telemetria), o MLflow (experimentos e
# modelos registrados) e os logs do Airflow. Depois dele, o próximo `make up` refaz a ingestão e o treino
# (cerca de 35 min). Não rode no dia da apresentação.
reset: ## derruba tudo e APAGA os volumes: banco, MLflow e o treino de ~35 min
	$(COMPOSE) down -v

ps: ## mostra o estado e a saúde de cada serviço
	$(COMPOSE) ps

test: ## roda o pytest no container tooling (os testes da solução no ar pulam se a API estiver fora)
	$(COMPOSE) run --rm tooling pytest

verify: ## checagem ponta a ponta da solução rodando (scripts/verify_e2e.py)
	$(PYTHON) scripts/verify_e2e.py

train: ## dispara a cadeia de DAGs: ingestão -> treino (cerca de 35 min) -> scoring
	$(COMPOSE) exec airflow-scheduler airflow dags trigger dag_ingestao_preparo

check: ## valida o docker-compose.yml com o .env (sem subir nada)
	$(COMPOSE) config -q
