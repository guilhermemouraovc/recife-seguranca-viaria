"""Retry com backoff exponencial no download dos CSVs (src/ingestao/fetch_datasets.baixar)."""
import logging

import pytest
import requests

from src.ingestao import fetch_datasets


class Resposta:
    def __init__(self, status: int = 200, conteudo: bytes = b"a;b\n1;2\n"):
        self.status_code, self.content = status, conteudo

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Server Error")


@pytest.fixture
def esperas(monkeypatch):
    """Registra as esperas no lugar de dormir."""
    feitas: list[float] = []
    monkeypatch.setattr(fetch_datasets.time, "sleep", feitas.append)
    return feitas


def _get_com(monkeypatch, respostas: list):
    """requests.get devolve (ou levanta) cada item de respostas, em ordem; guarda os kwargs."""
    chamadas: list[dict] = []

    def get(url, **kwargs):
        chamadas.append({"url": url, **kwargs})
        item = respostas.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(fetch_datasets.requests, "get", get)
    return chamadas


def test_primeira_tentativa_ok_nao_espera(monkeypatch, esperas):
    chamadas = _get_com(monkeypatch, [Resposta()])
    assert fetch_datasets.baixar("https://x/2024.csv") == b"a;b\n1;2\n"
    assert esperas == [] and len(chamadas) == 1
    assert chamadas[0]["timeout"] == fetch_datasets.TIMEOUT_S


def test_backoff_5_15_45_ate_dar_certo(monkeypatch, esperas, caplog):
    timeout = requests.exceptions.ReadTimeout("read timed out")
    _get_com(monkeypatch, [timeout, Resposta(503), requests.ConnectionError("reset"), Resposta()])
    with caplog.at_level(logging.INFO, logger=fetch_datasets.__name__):
        assert fetch_datasets.baixar("https://x/2018.csv") == b"a;b\n1;2\n"
    assert esperas == [5, 15, 45]
    tentativas = [r.getMessage() for r in caplog.records if "tentativa" in r.getMessage()]
    assert sum("baixando https://x/2018.csv" in m for m in tentativas) == 4
    assert sum("falhou" in m for m in tentativas) == 3


def test_ultima_falha_levanta_erro_com_a_url(monkeypatch, esperas):
    _get_com(monkeypatch, [requests.exceptions.ReadTimeout("t")] * 4)
    with pytest.raises(RuntimeError, match=r"https://x/2018\.csv") as erro:
        fetch_datasets.baixar("https://x/2018.csv")
    assert isinstance(erro.value.__cause__, requests.exceptions.ReadTimeout)
    assert esperas == [5, 15, 45]
