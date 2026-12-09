"""Tests for api/main.py with TestClient. Banco e MLflow são substituídos por dados falsos, então
estes testes rodam sem os serviços de pé (docker compose run --rm api pytest). Os da classe
TestCoberturaNaSolucao falam com a API de verdade e são pulados quando ela não responde (CI)."""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api.main as api
from src.modelagem import scoring
from src.modelagem.metricas import no_topo

CAMPEOES = {
    "y_vitima": {"nome": "risco-viario", "versao": "3", "run_id": "r1", "modelo": "random_forest",
                 "limiar": 0.5, "treinado_em": "2026-11-18T10:00:00+00:00"},
    "y_atropelamento": {"nome": "risco-viario-atropelamento", "versao": "2", "run_id": "r2", "modelo": "mlp",
                        "limiar": 0.1, "treinado_em": "2026-11-18T10:00:00+00:00"},
}
DIM = pd.DataFrame({"local_id": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"], "bairro": ["PINA", None],
                    "logradouro": ["AV X", "RUA Y"], "n_acidentes": [40, 3]})
SCORES = pd.DataFrame({"local_id": ["aaaaaaaaaaaa", "bbbbbbbbbbbb"], "trimestre_base": "2024Q4",
                       "trimestre_alvo": "2025Q1", "score_vitima": [0.9, 0.2], "score_atropelamento": [0.3, 0.01],
                       "risco_alto": [True, False], "versao_modelo": "3", "run_id": "r1"}).merge(DIM)
FEATURES = pd.DataFrame({"local_id": "aaaaaaaaaaaa", "trimestre": ["2024Q3", "2024Q4"],
                         "acidentes_1t": [2, 5], "acidentes_vitima_1t": [1, 4], "acidentes_4t": [9, 12]})


class ModeloFalso:
    def __init__(self, p):
        self.p = p

    def predict_proba(self, X):
        return np.column_stack([np.full(len(X), 1 - self.p), np.full(len(X), self.p)])


def _consultar(sql: str, **params) -> pd.DataFrame:
    if "FROM scores" in sql:
        return SCORES
    if "FROM dim_local" in sql:
        return DIM[DIM["local_id"] == params["id"]]
    if "FROM features" in sql:
        linhas = FEATURES[FEATURES["local_id"] == params["id"]]
        return linhas.iloc[::-1].head(1) if "LIMIT 1" in sql else linhas
    if "indicadores_ano" in sql:
        return pd.DataFrame([{"ano": 2024, "acidentes": 5000, "acidentes_com_vitima": 4400, "vitimas": 4800,
                              "vitimas_fatais": 30, "atropelamentos_com_vitima": 180, "com_pedestre": 300,
                              "com_ciclista": 150, "com_moto": 2500}])
    return pd.DataFrame({"ok": [1]})


@pytest.fixture(autouse=True)
def estado_limpo(monkeypatch):
    """Cada teste sobe a API do zero: o modelo e a curva de cobertura de um teste não vazam para o seguinte."""
    monkeypatch.setattr(api, "estado", {**api.estado, "carregado": None, "conferido_em": float("-inf")})
    monkeypatch.setattr(api, "cache_cobertura", {})


@pytest.fixture
def cliente(monkeypatch):
    monkeypatch.setattr(api, "consultar", _consultar)
    monkeypatch.setattr(api, "mlflow_ok", lambda: True)
    monkeypatch.setattr(scoring, "modelos_campeoes", lambda: CAMPEOES)
    monkeypatch.setattr(scoring, "carregar_modelos", lambda c: {"y_vitima": ModeloFalso(.8), "y_atropelamento": ModeloFalso(.05)})
    monkeypatch.setattr(scoring, "matriz", lambda linhas: linhas)  # o modelo falso não olha as colunas
    with TestClient(api.app) as c:
        yield c


def test_health(cliente):
    assert cliente.get("/health").json() == {"api": "ok", "banco": "ok", "mlflow": "ok", "modelo": "carregado",
                                             "detalhe_modelo": None}


def test_ranking_e_filtro_por_bairro(cliente):
    ranking = cliente.get("/locais", params={"limit": 10}).json()
    assert [r["local_id"] for r in ranking] == ["aaaaaaaaaaaa", "bbbbbbbbbbbb"]
    assert ranking[1]["bairro"] is None  # NaN do banco vira null, não erro
    so_pina = cliente.get("/locais", params={"bairro": "pina"}).json()
    assert [(r["posicao"], r["local_id"]) for r in so_pina] == [(1, "aaaaaaaaaaaa")]


def test_detalhe_e_404(cliente):
    d = cliente.get("/locais/aaaaaaaaaaaa").json()
    assert d["score"]["posicao"] == 1 and [h["acidentes"] for h in d["historico"]] == [2, 5]
    assert d["features_principais"]["acidentes_4t"] == 12
    assert cliente.get("/locais/zzzzzzzzzzzz").status_code == 404


def test_detalhe_sem_tabela_scores(cliente, monkeypatch):
    """Antes da primeira dag_scoring o detalhe sai com score nulo, não 503."""
    def sem_scores(sql: str, **params):
        if "FROM scores" in sql:
            raise RuntimeError('relation "scores" does not exist')
        return _consultar(sql, **params)

    monkeypatch.setattr(api, "consultar", sem_scores)
    r = cliente.get("/locais/aaaaaaaaaaaa")
    assert r.status_code == 200 and r.json()["score"] is None
    assert [h["acidentes"] for h in r.json()["historico"]] == [2, 5]


def test_recarrega_o_modelo_quando_o_champion_muda(cliente, monkeypatch):
    cargas = []
    monkeypatch.setattr(scoring, "carregar_modelos", lambda c: cargas.append(c) or {"y_vitima": ModeloFalso(.2)})
    versao = lambda: {m["alvo"]: m["versao"] for m in cliente.get("/modelo").json()}["y_vitima"]
    novos = {alvo: {**c, "versao": str(int(c["versao"]) + 1)} for alvo, c in CAMPEOES.items()}
    monkeypatch.setattr(scoring, "modelos_campeoes", lambda: novos)

    assert versao() == "3" and not cargas  # dentro do intervalo: nem consulta o registry
    monkeypatch.setitem(api.estado, "conferido_em", float("-inf"))  # passou o intervalo
    assert versao() == "4" and len(cargas) == 1
    assert cliente.post("/score", json={"local_id": "aaaaaaaaaaaa"}).json()["versao_modelo"] == "4"

    monkeypatch.setitem(api.estado, "conferido_em", float("-inf"))
    assert versao() == "4" and len(cargas) == 1  # mesma versão no registry: não baixa o modelo de novo

    monkeypatch.setattr(scoring, "modelos_campeoes", lambda: (_ for _ in ()).throw(RuntimeError("mlflow fora")))
    monkeypatch.setitem(api.estado, "conferido_em", float("-inf"))
    assert versao() == "4"  # MLflow fora: segue com o modelo que já tinha


def test_carregar_modelos_usa_a_versao_lida_e_nao_o_alias(monkeypatch):
    uris = []
    monkeypatch.setattr("mlflow.sklearn.load_model", uris.append)
    scoring.carregar_modelos(CAMPEOES)
    assert uris == ["models:/risco-viario/3", "models:/risco-viario-atropelamento/2"]


def test_score_sob_demanda(cliente):
    r = cliente.post("/score", json={"local_id": "aaaaaaaaaaaa"}).json()
    assert r["trimestre_base"] == "2024Q4" and r["trimestre_alvo"] == "2025Q1"
    assert r["score_vitima"] == pytest.approx(0.8) and r["risco_alto"] is True  # 0,8 >= limiar 0,5
    assert cliente.post("/score", json={"local_id": "zzzzzzzzzzzz"}).status_code == 404


def test_modelo_e_indicadores(cliente):
    assert {m["alvo"]: m["versao"] for m in cliente.get("/modelo").json()} == {"y_vitima": "3", "y_atropelamento": "2"}
    assert cliente.get("/indicadores").json()[0]["atropelamentos_com_vitima"] == 180


def test_sem_modelo_a_api_sobe_e_responde_503(monkeypatch):
    tentativas = []

    def sem_registro():
        tentativas.append(1)
        raise RuntimeError("sem registro")

    monkeypatch.setattr(api, "consultar", _consultar)
    monkeypatch.setattr(api, "mlflow_ok", lambda: False)
    monkeypatch.setattr(scoring, "modelos_campeoes", sem_registro)
    with TestClient(api.app) as c:
        assert c.get("/health").json()["modelo"] == "ausente"
        assert c.post("/score", json={"local_id": "aaaaaaaaaaaa"}).status_code == 503
        assert c.get("/modelo").status_code == 503
    assert len(tentativas) == 1  # só a da subida: dentro do intervalo o 503 sai sem chamar o MLflow


# ---------- GET /cobertura ----------

def _teste_sintetico(semente: int = 0) -> pd.DataFrame:
    """Painel com 3 trimestres de teste, 2024Q4 sem alvo (sai do teste) e scores com empates."""
    rng = np.random.default_rng(semente)
    linhas = []
    for tri in ["2024Q1", "2024Q2", "2024Q3", "2024Q4"]:
        for i in range(40):
            linhas.append({"local_id": f"{i:012x}", "trimestre": tri, "s": float(rng.integers(0, 6)),
                           "y_vitima": np.nan if tri == "2024Q4" else float(rng.random() < .3),
                           "y_atropelamento": np.nan if tri == "2024Q4" else float(rng.random() < .05)})
    return pd.DataFrame(linhas)


class ModeloPelaColuna:
    """Devolve a coluna s como score: o ranking fica conhecido e com empates."""
    chamadas = 0

    def predict_proba(self, X):
        ModeloPelaColuna.chamadas += 1
        return np.column_stack([1 - X["s"] / 10, X["s"] / 10])


@pytest.fixture
def cliente_cobertura(cliente, monkeypatch):
    teste = _teste_sintetico()

    def consultar(sql: str, **params):
        if "FROM features WHERE trimestre BETWEEN" in sql:
            return teste[teste["trimestre"].between(params["ini"], params["fim"])]
        return _consultar(sql, **params)

    monkeypatch.setattr(api, "consultar", consultar)
    monkeypatch.setattr(scoring, "carregar_modelos", lambda c: {"y_vitima": ModeloPelaColuna(),
                                                                "y_atropelamento": ModeloPelaColuna()})
    monkeypatch.setitem(api.estado, "carregado", None)  # a subida do cliente já carregou o ModeloFalso
    monkeypatch.setitem(api.estado, "conferido_em", float("-inf"))
    ModeloPelaColuna.chamadas = 0
    return cliente, teste


@pytest.mark.parametrize("alvo", ["y_vitima", "y_atropelamento"])
def test_cobertura_bate_com_o_recall_at_k_do_treino(cliente_cobertura, alvo):
    """Mesma definição do no_topo (metricas.py), inclusive com empates no corte."""
    cliente, teste = cliente_cobertura
    r = cliente.get("/cobertura", params={"alvo": alvo})
    assert r.status_code == 200
    d = r.json()
    rotulado = teste.dropna(subset=[alvo]).sort_values(["trimestre", "local_id"], kind="stable")
    assert d["periodo_teste"] == "2024Q1–2024Q3" and len(d["trimestres"]) == 3
    assert d["prevalencia"] == pytest.approx(rotulado[alvo].mean())
    assert d["locais_por_trimestre"] == 40
    pontos = {p["k"]: p for p in d["pontos"]}
    assert sorted(pontos) == list(range(1, 41))  # menos de 500 locais: todos os k
    for k in (1, 5, 10, 20, 40):
        recall, precisao = no_topo(rotulado[alvo].astype(int), rotulado["s"].to_numpy() / 10,
                                   rotulado["trimestre"], k)
        assert pontos[k]["recall"] == pytest.approx(recall) and pontos[k]["precisao"] == pytest.approx(precisao)
        assert pontos[k]["recall"] <= pontos[k]["teto_recall"] <= 1
    assert pontos[40]["recall"] == pytest.approx(1.0) and pontos[40]["teto_recall"] == pytest.approx(1.0)


def test_cobertura_locais_e_teto(cliente_cobertura):
    cliente, teste = cliente_cobertura
    d = cliente.get("/cobertura").json()  # padrão: y_vitima
    positivos = teste[teste["trimestre"] < "2024Q4"].groupby("trimestre")["y_vitima"].sum()
    assert [t["locais_com_acidente"] for t in d["trimestres"]] == positivos.astype(int).tolist()
    assert d["locais_com_acidente_por_trimestre"] == pytest.approx(positivos.mean())
    p5 = next(p for p in d["pontos"] if p["k"] == 5)
    assert p5["teto_recall"] == pytest.approx(np.mean([min(5, n) / n for n in positivos]))
    assert p5["locais_com_acidente"] == pytest.approx(p5["precisao"] * 5)


def test_cobertura_calcula_uma_vez_por_versao(cliente_cobertura, monkeypatch):
    cliente, _ = cliente_cobertura
    cliente.get("/cobertura")
    cliente.get("/cobertura")
    assert ModeloPelaColuna.chamadas == 1  # segunda chamada vem do cache
    novos = {alvo: {**c, "versao": "9"} for alvo, c in CAMPEOES.items()}
    monkeypatch.setattr(scoring, "modelos_campeoes", lambda: novos)
    monkeypatch.setitem(api.estado, "conferido_em", float("-inf"))
    assert cliente.get("/cobertura").json()["versao_modelo"] == "9"
    assert ModeloPelaColuna.chamadas == 2  # @champion novo: recalcula


def test_cobertura_marcos_depois_de_500():
    ks = api._ks(1673)
    assert ks[:500] == list(range(1, 501))
    assert ks[500:] == list(range(550, 1673, 50)) + [1673]


def test_cobertura_erros(cliente_cobertura, monkeypatch):
    cliente, _ = cliente_cobertura
    assert cliente.get("/cobertura", params={"alvo": "y_outro"}).status_code == 422

    def sem_features(sql: str, **params):
        if "FROM features" in sql:
            raise RuntimeError('relation "features" does not exist')
        return _consultar(sql, **params)

    monkeypatch.setattr(api, "consultar", sem_features)
    assert cliente.get("/cobertura").status_code == 503


def test_cobertura_sem_modelo_responde_503(monkeypatch):
    monkeypatch.setattr(api, "consultar", _consultar)
    monkeypatch.setattr(api, "mlflow_ok", lambda: False)
    monkeypatch.setattr(scoring, "modelos_campeoes", lambda: (_ for _ in ()).throw(RuntimeError("sem registro")))
    with TestClient(api.app) as c:
        assert c.get("/cobertura").status_code == 503


# ---------- contra a solução no ar (pulados se a API não responde) ----------

API_URL = os.environ.get("API_URL", "http://api:8000")
RESULTADOS = Path(__file__).resolve().parents[1] / "reports" / "resultados" / "campeao.csv"


def _api_no_ar() -> bool:
    import requests

    try:
        return requests.get(f"{API_URL}/health", timeout=2).ok
    except requests.RequestException:
        return False


@pytest.mark.skipif(not _api_no_ar(), reason=f"API fora do ar em {API_URL} (suba com make up)")
@pytest.mark.skipif(not RESULTADOS.exists(), reason="reports/resultados/campeao.csv não montado neste container")
class TestCoberturaNaSolucao:
    """A /cobertura em k=50 e k=100 tem de reproduzir o teste de 2024 de reports/resultados/."""

    @pytest.mark.parametrize("alvo", ["y_vitima", "y_atropelamento"])
    @pytest.mark.parametrize("k", [50, 100])
    def test_recall_e_precisao_iguais_ao_relatorio(self, alvo, k):
        import requests

        r = requests.get(f"{API_URL}/cobertura", params={"alvo": alvo}, timeout=120)
        if r.status_code == 503:
            pytest.skip(f"API sem modelo ou sem features ainda: {r.json().get('detail')}")
        ponto = next(p for p in r.json()["pontos"] if p["k"] == k)
        esperado = pd.read_csv(RESULTADOS).set_index("alvo").loc[alvo]
        assert ponto["recall"] == pytest.approx(esperado[f"test_recall_at_{k}"], abs=1e-4)
        assert ponto["precisao"] == pytest.approx(esperado[f"test_precisao_at_{k}"], abs=1e-4)
