"""Checagem ponta a ponta da solução no ar, na ordem do fluxo do dado (make verify).

    python3 scripts/verify_e2e.py

Só biblioteca padrão do Python: roda no host, ao lado do docker compose, sem venv. O banco é consultado
por `docker compose exec postgres psql`, sem driver Python. Imprime PASS/FAIL por item e
"N de N checagens passaram" no fim; sai com código 1 se alguma falhar.

Endereços por variável de ambiente; sem ela, vale a porta do .env (ou o padrão do .env.example):
    API_URL        http://localhost:$API_PORT        (8000)
    MLFLOW_URL     http://localhost:$MLFLOW_PORT     (5000)
    AIRFLOW_URL    http://localhost:$AIRFLOW_PORT    (8080), login AIRFLOW_ADMIN_USER / AIRFLOW_ADMIN_PASSWORD
    DASHBOARD_URL  http://localhost:$DASHBOARD_PORT  (8501)
    COMPOSE        comando do compose ("docker compose")
    ESPERA_TELEMETRIA_S  quanto esperar por linhas novas de telemetria (15)
"""
import csv
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DAGS = ["dag_ingestao_preparo", "dag_treino", "dag_scoring"]
REGISTROS = {"y_vitima": "risco-viario", "y_atropelamento": "risco-viario-atropelamento"}
TOLERANCIA = 1e-4  # reports/resultados/ grava 4 casas


def ler_env() -> dict:
    """.env (ou .env.example) da raiz, sobrescrito pelas variáveis de ambiente do shell."""
    valores = {}
    for nome in (".env.example", ".env"):
        arquivo = RAIZ / nome
        if arquivo.exists():
            for linha in arquivo.read_text(encoding="utf-8").splitlines():
                linha = linha.strip()
                if linha and not linha.startswith("#") and "=" in linha:
                    chave, valor = linha.split("=", 1)
                    valores[chave.strip()] = valor.strip().strip('"').strip("'")
    valores.update(os.environ)
    return valores


ENV = ler_env()
API = ENV.get("API_URL", f"http://localhost:{ENV.get('API_PORT', '8000')}").rstrip("/")
MLFLOW = ENV.get("MLFLOW_URL", f"http://localhost:{ENV.get('MLFLOW_PORT', '5000')}").rstrip("/")
AIRFLOW = ENV.get("AIRFLOW_URL", f"http://localhost:{ENV.get('AIRFLOW_PORT', '8080')}").rstrip("/")
DASHBOARD = ENV.get("DASHBOARD_URL", f"http://localhost:{ENV.get('DASHBOARD_PORT', '8501')}").rstrip("/")
COMPOSE = shlex.split(ENV.get("COMPOSE", "docker compose"))
ESPERA_TELEMETRIA_S = float(ENV.get("ESPERA_TELEMETRIA_S", "15"))


class Falha(Exception):
    pass


def http(metodo: str, url: str, corpo: dict | None = None, cabecalhos: dict | None = None, timeout: float = 30):
    """(status, corpo) de uma requisição; corpo em JSON quando der para decodificar."""
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(url, data=dados, method=metodo,
                                    headers={"Content-Type": "application/json", **(cabecalhos or {})})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            status, bruto = r.status, r.read()
    except urllib.error.HTTPError as erro:
        status, bruto = erro.code, erro.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError) as erro:
        raise Falha(f"{url} não responde ({getattr(erro, 'reason', erro)})") from erro
    try:
        return status, json.loads(bruto)
    except ValueError:
        return status, bruto.decode("utf-8", "replace")


def get_ok(url: str, **kw):
    status, corpo = http("GET", url, **kw)
    if status != 200:
        raise Falha(f"GET {url} respondeu {status}: {str(corpo)[:200]}")
    return corpo


def psql(sql: str) -> str:
    """Consulta no Postgres do compose, com o usuário e o banco do próprio container."""
    comando = COMPOSE + ["exec", "-T", "postgres", "sh", "-c",
                         f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc {shlex.quote(sql)}']
    r = subprocess.run(comando, cwd=RAIZ, capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise Falha(f"psql falhou: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout.strip()


# ---------- as checagens, na ordem do fluxo do dado ----------

def telemetria() -> str:
    """Simulador -> MQTT -> ingestor -> Postgres: linhas novas na tabela telemetria."""
    antes = int(psql("SELECT coalesce(max(id), 0) FROM telemetria") or 0)
    limite = time.monotonic() + ESPERA_TELEMETRIA_S
    while time.monotonic() < limite:
        time.sleep(1)
        novas = int(psql(f"SELECT count(*) FROM telemetria WHERE id > {antes}"))
        if novas:
            ultima = psql("SELECT device_id || ' em ' || local_id || ', ' || velocidade_kmh || ' km/h' "
                          "FROM telemetria ORDER BY id DESC LIMIT 1")
            return f"{novas} linha(s) nova(s) em {ESPERA_TELEMETRIA_S - (limite - time.monotonic()):.0f} s; última: {ultima}"
    raise Falha(f"nenhuma linha nova em telemetria em {ESPERA_TELEMETRIA_S:.0f} s "
                "(confira: docker compose logs --tail 20 simulador ingestor)")


def airflow() -> str:
    get_ok(f"{AIRFLOW}/api/v2/monitor/health")
    status, token = http("POST", f"{AIRFLOW}/auth/token", {"username": ENV.get("AIRFLOW_ADMIN_USER", "admin"),
                                                         "password": ENV.get("AIRFLOW_ADMIN_PASSWORD", "")})
    if status not in (200, 201) or "access_token" not in token:
        raise Falha(f"login no Airflow falhou ({status}); confira AIRFLOW_ADMIN_USER/PASSWORD no .env")
    auth = {"Authorization": f"Bearer {token['access_token']}"}
    estados, problemas = [], []
    for dag in DAGS:
        runs = get_ok(f"{AIRFLOW}/api/v2/dags/{dag}/dagRuns?order_by=-start_date&limit=1", cabecalhos=auth)
        run = (runs.get("dag_runs") or [None])[0]
        if run is None:
            problemas.append(f"{dag} nunca rodou")
            continue
        estado = run.get("state")
        estados.append(f"{dag}={estado} ({(run.get('end_date') or run.get('start_date') or '')[:16]})")
        if estado == "failed":
            problemas.append(f"última execução da {dag} falhou")
    if problemas:
        raise Falha("; ".join(problemas) + (" | " + ", ".join(estados) if estados else ""))
    return ", ".join(estados)


def mlflow() -> str:
    get_ok(f"{MLFLOW}/health")
    versoes = []
    for alvo, nome in REGISTROS.items():
        status, corpo = http("GET", f"{MLFLOW}/api/2.0/mlflow/registered-models/alias?name={nome}&alias=champion")
        if status != 200:
            raise Falha(f"{nome}@champion não registrado ({status}); a dag_treino registra (cerca de 35 min)")
        versoes.append(f"{nome}@champion v{corpo['model_version']['version']}")
    return ", ".join(versoes)


def api() -> str:
    # A /health só informa o estado; quem reconfere o @champion no MLflow são as rotas que usam o
    # modelo. Logo depois de um treino novo, ela ainda mostra o estado antigo até uma dessas rotas rodar.
    http("GET", f"{API}/modelo")
    saude = get_ok(f"{API}/health")
    esperado = {"api": "ok", "banco": "ok", "mlflow": "ok", "modelo": "carregado"}
    if any(saude.get(k) != v for k, v in esperado.items()):
        raise Falha(f"/health: {saude}")
    locais = get_ok(f"{API}/locais?limit=5")
    if not locais:
        raise Falha("GET /locais veio vazio (rode a dag_scoring)")
    primeiro = locais[0]
    status, score = http("POST", f"{API}/score", {"local_id": primeiro["local_id"]})
    if status != 200:
        raise Falha(f"POST /score respondeu {status}: {str(score)[:200]}")
    campos = {"local_id", "trimestre_base", "trimestre_alvo", "score_vitima", "risco_alto", "versao_modelo"}
    if not campos <= set(score) or not 0 <= score["score_vitima"] <= 1:
        raise Falha(f"POST /score com resposta inválida: {score}")
    return (f"/health ok; /locais: 1º {primeiro['logradouro']} ({primeiro['bairro']}); POST /score: "
            f"{score['score_vitima']:.3f} para {score['trimestre_alvo']}, modelo v{score['versao_modelo']}")


def cobertura() -> str:
    with (RAIZ / "reports" / "resultados" / "campeao.csv").open(encoding="utf-8") as f:
        relatorio = {linha["alvo"]: linha for linha in csv.DictReader(f)}
    partes, erros = [], []
    for alvo in REGISTROS:
        curva = get_ok(f"{API}/cobertura?alvo={alvo}", timeout=120)
        ponto = next(p for p in curva["pontos"] if p["k"] == 50)
        esperado = float(relatorio[alvo]["test_recall_at_50"])
        partes.append(f"{alvo} Recall@50 {ponto['recall']:.4f} (relatório {esperado:.4f})")
        if abs(ponto["recall"] - esperado) > TOLERANCIA:
            erros.append(alvo)
    if erros:
        raise Falha("difere de reports/resultados/campeao.csv: " + "; ".join(partes))
    return "; ".join(partes)


def dashboard() -> str:
    status, _ = http("GET", f"{DASHBOARD}/")
    if status != 200:
        raise Falha(f"GET {DASHBOARD}/ respondeu {status}")
    saude = http("GET", f"{DASHBOARD}/_stcore/health")[1]
    return f"HTTP 200 em {DASHBOARD} (Streamlit: {str(saude).strip()})"


CHECAGENS = [
    ("Telemetria chegando ao Postgres via MQTT", telemetria),
    ("Airflow no ar e última execução de cada DAG", airflow),
    ("MLflow no ar e @champion dos dois alvos", mlflow),
    ("API: /health, GET /locais e POST /score", api),
    ("GET /cobertura igual ao teste de reports/resultados/", cobertura),
    ("Dashboard respondendo", dashboard),
]


def main() -> int:
    passaram = 0
    for i, (nome, checar) in enumerate(CHECAGENS, 1):
        try:
            detalhe = checar()
            passaram += 1
            print(f"PASS  {i}. {nome}\n        {detalhe}", flush=True)
        except Falha as erro:
            print(f"FAIL  {i}. {nome}\n        {erro}", flush=True)
        except Exception as erro:  # qualquer surpresa vira FAIL do item, não derruba as checagens seguintes
            print(f"FAIL  {i}. {nome}\n        {type(erro).__name__}: {erro}", flush=True)
    print(f"\n{passaram} de {len(CHECAGENS)} checagens passaram")
    return 0 if passaram == len(CHECAGENS) else 1


if __name__ == "__main__":
    sys.exit(main())
