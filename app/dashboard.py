"""Dashboard Streamlit da solução (ARCHITECTURE.md, seção 11), para o técnico da CTTU que decide onde
agir no próximo trimestre.

Consome a API (ranking, detalhe, POST /score, cobertura, métricas, modelo, indicadores) e o MQTT
(telemetria, status dos serviços e aviso de scores novos); não lê o Postgres direto. A aba "Modelo e
cobertura" lê os gráficos e a comparação entre modelos do MLflow; a aba "Operação" consulta a API do
Airflow para a última execução de cada DAG. Três abas:

1. Onde agir: ranking com filtros, ficha do local, inferência sob demanda e a lista de vistoria;
2. Modelo e cobertura: simulador "quantos locais a CTTU consegue vistoriar?" sobre o teste de 2024
   (GET /cobertura) e as métricas do campeão;
3. Operação: serviços, DAGs, modelo em uso, telemetria ao vivo e indicadores do Projeto 6.
"""
import json
import os
import tempfile
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
AIRFLOW = os.environ.get("AIRFLOW_URL", "http://airflow-api-server:8080")
DAGS = ["dag_ingestao_preparo", "dag_treino", "dag_scoring"]
FUSO = "America/Recife"
ALVOS = {"y_vitima": "Acidente com vítima", "y_atropelamento": "Atropelamento"}
COLUNA_SCORE = {"y_vitima": "score_vitima", "y_atropelamento": "score_atropelamento"}
# Rótulos das features principais que a API devolve em /locais/{local_id}.
ATRIBUTOS = {
    "acidentes_4t": "Acidentes nos últimos 4 trimestres",
    "acidentes_vitima_4t": "Acidentes com vítima nos últimos 4 trimestres",
    "rel_acidentes_vitima_4t": "Participação nos acidentes com vítima da cidade (4 trimestres)",
    "acidentes_fatal_4t": "Acidentes fatais nos últimos 4 trimestres",
    "trimestres_desde_acidente_vitima": "Trimestres desde o último acidente com vítima",
    "trimestres_consecutivos_com_acidente": "Trimestres seguidos com acidente",
    "acidentes_bairro_1t": "Acidentes no bairro no último trimestre",
    "velocidade_max_via": "Velocidade máxima da via (km/h)",
    "media_pedestre": "Pedestres envolvidos por acidente (média)",
    "media_moto": "Motos envolvidas por acidente (média)",
}
K_PADRAO = 50

st.set_page_config(page_title="Antecipa Recife", layout="wide")
st.session_state.setdefault("k_vistoria", K_PADRAO)


# ---------- acesso à API, ao MQTT, ao Airflow e ao MLflow ----------

def api(caminho: str, **params):
    """GET na API; None se ela estiver fora ou responder erro (quem chama mostra o "aquecendo")."""
    try:
        r = requests.get(f"{API}{caminho}", params=params, timeout=15)
        return r.json() if r.ok else None
    except requests.RequestException:
        return None


# ---------- telas de "aquecendo": o que falta, em que etapa nasce e como conferir ----------

@dataclass(frozen=True)
class Falta:
    o_que: str
    etapa: str
    comando: str
    detalhe: str | None = None


FALTAS = {
    "api": Falta("A API não está respondendo",
                 "Serviço api do Docker Compose. Ele sobe com make up, depois que o Postgres e o MLflow ficam "
                 "saudáveis, e reinicia sozinho se cair.",
                 "docker compose ps api && docker compose logs --tail 20 api"),
    "modelo": Falta("Ainda não há modelo @champion no MLflow",
                    "dag_treino, que roda sozinha depois da dag_ingestao_preparo e leva cerca de 35 min. "
                    "A API passa a usar o modelo em até 1 min depois do registro.",
                    "docker compose exec airflow-scheduler airflow dags list-runs dag_treino --limit 3"),
    "ranking": Falta("Ainda não há ranking de locais",
                     "dag_scoring, que grava a tabela scores logo depois de cada treino e toda semana.",
                     "docker compose exec airflow-scheduler airflow dags list-runs dag_scoring --limit 3"),
    "features": Falta("Ainda não há dados preparados (tabelas features e indicadores_ano)",
                      "dag_ingestao_preparo, que roda na subida (cerca de 1 min) e baixa os CSVs do portal.",
                      "docker compose exec airflow-scheduler airflow dags list-runs dag_ingestao_preparo --limit 3"),
    "telemetria": Falta("Nenhuma passagem do módulo veicular recebida nesta sessão",
                        "Serviço simulador, que publica em viario/telemetria a cada poucos segundos "
                        "(SIMULADOR_INTERVALO_S); o dashboard recebe pelo MQTT.",
                        "docker compose logs --tail 5 simulador"),
    "airflow": Falta("O Airflow não está respondendo",
                     "Serviço airflow-api-server, que sobe depois do airflow-init (migração do banco).",
                     "docker compose ps airflow-api-server airflow-scheduler"),
    "status": Falta("Nenhum status de serviço recebido em viario/status/#",
                    "Cada serviço publica o próprio status no broker ao conectar (mensagem retida).",
                    "docker compose ps mosquitto ingestor simulador"),
}


def diagnosticar(recurso: str) -> Falta:
    """Qual etapa do pipeline ainda não criou o recurso: confere primeiro a API e o modelo, que vêm antes."""
    saude = api("/health")
    if saude is None:
        return FALTAS["api"]
    if recurso in ("ranking", "cobertura", "metricas", "modelo") and saude.get("modelo") != "carregado":
        return replace(FALTAS["modelo"], detalhe=saude.get("detalhe_modelo"))
    if recurso == "cobertura":
        return replace(FALTAS["features"], o_que="A curva de cobertura ainda não pode ser calculada",
                       detalhe="GET /cobertura precisa do @champion e das linhas de teste de 2024 da tabela features.")
    return FALTAS.get(recurso, FALTAS["features"])


def aquecendo(falta: Falta | str) -> None:
    """O componente único das telas de "aquecendo": o que falta, a etapa que cria e o comando para conferir."""
    falta = diagnosticar(falta) if isinstance(falta, str) else falta
    with st.container(border=True):
        st.markdown(f"**⏳ Aquecendo: {falta.o_que}**")
        st.markdown(f"Quem cria: {falta.etapa}")
        if falta.detalhe:
            st.caption(f"Detalhe: {falta.detalhe}")
        st.code(falta.comando, language="bash")


@st.cache_data(ttl=60, show_spinner=False)
def _ranking() -> list[dict]:
    ranking = api("/locais", limit=2000)  # 2000 é o máximo da API e cobre todos os locais
    if not ranking:
        raise RuntimeError("API sem ranking")  # exceção não entra no cache: tenta de novo no próximo ciclo
    return ranking


def ranking() -> list[dict] | None:
    try:
        return _ranking()
    except RuntimeError:
        return None


@st.cache_data(ttl=600, show_spinner=False)
def _cobertura(alvo: str) -> dict:
    dados = api("/cobertura", alvo=alvo)
    if not dados:
        raise RuntimeError("API sem cobertura")
    return dados


def cobertura(alvo: str) -> dict | None:
    """Curva do simulador; muda só com um @champion novo, então o cache pode ser longo."""
    try:
        return _cobertura(alvo)
    except RuntimeError:
        return None


def nomes_locais() -> dict:
    """local_id -> "bairro · logradouro", do ranking da API (a telemetria só traz o hash)."""
    return {r["local_id"]: f"{r['bairro']} · {r['logradouro']}" for r in ranking() or []}


def data_hora(iso: str | None, formato: str = "%d/%m/%Y %H:%M") -> str:
    """Timestamp ISO (UTC quando vem sem fuso) no horário do Recife."""
    if not iso:
        return "—"
    t = pd.Timestamp(iso)
    return (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert(FUSO).strftime(formato)


def pct(v: float, casas: int = 1) -> str:
    return f"{v * 100:.{casas}f}%".replace(".", ",")


def num(v: float, casas: int = 0) -> str:
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


@st.cache_resource
def ouvinte_mqtt() -> dict:
    """Um assinante por processo do Streamlit; guarda as últimas mensagens em memória."""
    from src.comum import mqtt

    dados = {"telemetria": deque(maxlen=5000), "status": {}, "modelo": None}

    def ao_conectar(cl, *_):
        cl.subscribe([("viario/telemetria", 0), ("viario/status/#", 1), ("viario/modelo/versao", 1)])
        mqtt.publicar_status(cl, "dashboard")

    def ao_receber(cl, userdata, msg):
        try:
            corpo = json.loads(msg.payload)
        except ValueError:
            return
        if msg.topic == "viario/telemetria":
            dados["telemetria"].append(corpo)
        elif msg.topic.startswith("viario/status/"):
            dados["status"][msg.topic.rsplit("/", 1)[-1]] = corpo
        else:
            dados["modelo"] = corpo

    c = mqtt.cliente("dashboard")
    c.on_connect, c.on_message = ao_conectar, ao_receber
    c.connect_async(mqtt.HOST, mqtt.PORTA)
    c.loop_start()
    return dados


@st.cache_data(ttl=30, show_spinner=False)
def ultimas_execucoes() -> pd.DataFrame | None:
    """Última execução de cada DAG pela API do Airflow 3 (token do simple auth manager)."""
    try:
        token = requests.post(f"{AIRFLOW}/auth/token", timeout=5, json={
            "username": os.environ["AIRFLOW_ADMIN_USER"], "password": os.environ["AIRFLOW_ADMIN_PASSWORD"]}).json()["access_token"]
        linhas = []
        for dag in DAGS:
            r = requests.get(f"{AIRFLOW}/api/v2/dags/{dag}/dagRuns", params={"order_by": "-start_date", "limit": 1},
                             headers={"Authorization": f"Bearer {token}"}, timeout=5).json()
            run = (r.get("dag_runs") or [{}])[0]
            linhas.append({"DAG": dag, "Estado": run.get("state", "nunca rodou"), "Início": data_hora(run.get("start_date")),
                           "Fim": data_hora(run.get("end_date"))})
        return pd.DataFrame(linhas)
    except (requests.RequestException, KeyError, ValueError):
        return None  # Airflow fora ou ainda migrando: a aba mostra o "aquecendo"


@st.cache_data(ttl=3600, show_spinner=False)
def artefato(run_id: str, caminho: str) -> str:
    """Caminho local de um artefato do run; baixa uma vez, numa pasta fixa por run (o run não muda)."""
    import mlflow

    destino = Path(tempfile.gettempdir()) / "artefatos_mlflow" / run_id
    destino.mkdir(parents=True, exist_ok=True)
    return mlflow.artifacts.download_artifacts(run_id=run_id, artifact_path=caminho, dst_path=str(destino))


def limiares() -> dict:
    """Limiar de risco alto de cada alvo (o que maximizou o F1 na validação), de /modelo."""
    return {m["alvo"]: m["limiar"] for m in api("/modelo") or []}


def tabela_ranking(locais: list[dict], alvo: str) -> pd.DataFrame:
    """Ranking ordenado pelo score do alvo, com a posição na cidade e a marca de risco alto do alvo."""
    tabela = pd.DataFrame(locais)
    coluna = COLUNA_SCORE[alvo]
    if alvo != "y_vitima":  # a API marca risco_alto pelo alvo primário; aqui vale o limiar do alvo escolhido
        limiar = limiares().get(alvo)
        tabela["risco_alto"] = tabela[coluna] >= limiar if limiar is not None else False
        tabela = tabela.sort_values(coluna, ascending=False, ignore_index=True)
        tabela["posicao"] = tabela.index + 1
    return tabela


dados_mqtt = ouvinte_mqtt()
st.title("Antecipa Recife")
st.caption("Locais do Recife com maior risco de acidente com vítima no próximo trimestre. "
           "Dados: CTTU / Portal de Dados Abertos do Recife.")


def resumo() -> None:
    """Frase-resumo e faixa de números do topo; tudo vem da API (o horário dos scores, do aviso MQTT
    viario/modelo/versao que a dag_scoring publica retido)."""
    locais, cob = ranking(), cobertura("y_vitima")
    if locais is None:
        aquecendo("ranking")
        return
    em_risco = sum(r["risco_alto"] for r in locais)
    aviso = dados_mqtt["modelo"] or {}
    frase = f"Para **{locais[0]['trimestre_alvo']}**, **{num(em_risco)} locais** estão em risco alto de acidente com vítima."
    p50 = next((p for p in cob["pontos"] if p["k"] == K_PADRAO), None) if cob else None
    if p50:
        frase += (f" Os {K_PADRAO} primeiros do ranking cobriram **{pct(p50['recall'])}** dos locais com acidente com "
                  f"vítima no teste de {cob['periodo_teste']} ({num(p50['locais_com_acidente'])} de "
                  f"{num(cob['locais_com_acidente_por_trimestre'])} por trimestre; o máximo possível era "
                  f"{pct(p50['teto_recall'])}).")
    st.markdown(frase)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Locais monitorados", num(len(locais)))
    c2.metric("Em risco alto", num(em_risco))
    c3.metric(f"Cobertura dos {K_PADRAO} primeiros (teste)", pct(p50["recall"]) if p50 else "—",
              help=f"Recall@{K_PADRAO} no teste de 2024 (GET /cobertura)")
    c4.metric("Última atualização dos scores", data_hora(aviso.get("gerado_em")),
              help="Horário em que a dag_scoring publicou os scores (viario/modelo/versao)")


resumo()
abas = st.tabs(["Onde agir", "Modelo e cobertura", "Operação"])

# ---------- 1. Onde agir ----------
with abas[0]:
    locais = ranking()
    if locais is None:
        aquecendo("ranking")
    else:
        f1, f2 = st.columns([1, 2])
        alvo = f1.radio("Risco de", list(ALVOS), format_func=ALVOS.get, horizontal=True, key="alvo_ranking")
        tabela = tabela_ranking(locais, alvo)
        bairro = f2.selectbox("Bairro", ["(todos)"] + sorted(tabela["bairro"].dropna().unique()))
        if bairro != "(todos)":
            tabela = tabela[tabela["bairro"] == bairro].reset_index(drop=True)
        coluna = COLUNA_SCORE[alvo]
        st.caption(f"Previsão para {tabela['trimestre_alvo'].iloc[0] if len(tabela) else '—'}, a partir dos dados até "
                   f"{tabela['trimestre_base'].iloc[0] if len(tabela) else '—'}. Posição no ranking da cidade inteira. "
                   "Clique numa linha para ver a ficha do local.")
        exibida = tabela.assign(risco=tabela["risco_alto"].map({True: "▲ alto", False: ""}))
        selecao = st.dataframe(
            exibida, hide_index=True, width="stretch", height=380, key="tabela_ranking",
            on_select="rerun", selection_mode="single-row",
            column_order=["posicao", "logradouro", "bairro", coluna, "risco"],
            column_config={
                "posicao": st.column_config.NumberColumn("Posição", format="%d", width="small"),
                "logradouro": st.column_config.TextColumn("Local"),
                "bairro": st.column_config.TextColumn("Bairro"),
                coluna: st.column_config.ProgressColumn(
                    "Score", min_value=0.0, max_value=1.0, format="%.3f",
                    help="Probabilidade estimada pelo modelo para o próximo trimestre"),
                "risco": st.column_config.TextColumn("Risco", help="Score acima do limiar escolhido na validação de 2023"),
            })
        linhas = selecao.selection.rows if selecao else []
        escolhido = tabela.iloc[linhas[0]] if linhas else (tabela.iloc[0] if len(tabela) else None)

        k = st.session_state["k_vistoria"]
        lista = tabela.head(k)[["posicao", "local_id", "bairro", "logradouro", "score_vitima", "score_atropelamento",
                                "risco_alto", "trimestre_alvo"]]
        st.download_button(
            f"Baixar lista de vistoria (CSV): {len(lista)} primeiros", lista.to_csv(index=False).encode("utf-8"),
            file_name=f"vistoria_{alvo}_top{k}_{lista['trimestre_alvo'].iloc[0] if len(lista) else ''}.csv",
            mime="text/csv", help="Os k primeiros do ranking acima (com o filtro de bairro), com o mesmo k do "
                                  "simulador da aba Modelo e cobertura.")

        if escolhido is not None:
            st.divider()
            detalhe = api(f"/locais/{escolhido['local_id']}")
            if detalhe is None:
                aquecendo("ranking")
            else:
                st.subheader(f"{detalhe['logradouro']} — {detalhe['bairro']}")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Posição no ranking", f"{int(escolhido['posicao'])}º")
                c2.metric("Score de acidente com vítima", f"{escolhido['score_vitima']:.3f}")
                c3.metric("Score de atropelamento", "—" if pd.isna(escolhido["score_atropelamento"])
                          else f"{escolhido['score_atropelamento']:.3f}")
                c4.metric("Acidentes na série (2015–2024)", num(detalhe["n_acidentes_serie"]))

                d1, d2 = st.columns([3, 2])
                with d1:
                    st.markdown("**Histórico trimestral**")
                    historico = pd.DataFrame(detalhe["historico"]).rename(
                        columns={"acidentes": "Acidentes", "acidentes_vitima": "Com vítima"})
                    if historico.empty:
                        st.caption("Sem histórico nas features.")
                    else:
                        longo = historico.melt("trimestre", var_name="série", value_name="acidentes")
                        st.altair_chart(alt.Chart(longo).mark_line(point=True).encode(
                            x=alt.X("trimestre:N", title=None),
                            y=alt.Y("acidentes:Q", title="acidentes"),
                            color=alt.Color("série:N", title=None, legend=alt.Legend(orient="bottom")),
                            tooltip=["trimestre", "série", "acidentes"]), width="stretch")
                with d2:
                    st.markdown("**Principais atributos (último trimestre)**")
                    atributos = pd.DataFrame([{"Atributo": ATRIBUTOS.get(c, c), "Valor": v}
                                              for c, v in detalhe["features_principais"].items()])
                    st.dataframe(atributos, hide_index=True, width="stretch",
                                 column_config={"Valor": st.column_config.NumberColumn(format="%.3g")})

                passagens = [p for p in dados_mqtt["telemetria"] if p.get("local_id") == escolhido["local_id"]]
                if passagens:
                    st.markdown("**Telemetria do módulo neste local (nesta sessão)**")
                    t1, t2, t3 = st.columns(3)
                    t1.metric("Passagens", len(passagens))
                    t2.metric("Velocidade média", f"{num(sum(p['velocidade_kmh'] for p in passagens) / len(passagens), 1)} km/h")
                    t3.metric("Frenagens bruscas", sum(bool(p["frenagem_brusca"]) for p in passagens))

                if st.button("Calcular risco agora", type="primary",
                             help="Inferência sob demanda (POST /score) com o modelo @champion em uso"):
                    try:
                        r = requests.post(f"{API}/score", json={"local_id": escolhido["local_id"]}, timeout=30)
                        st.session_state["inferencia"] = (r.json() if r.ok else {"erro": r.text},
                                                          datetime.now(timezone.utc).isoformat())
                    except requests.RequestException as erro:
                        st.session_state["inferencia"] = ({"erro": str(erro)}, datetime.now(timezone.utc).isoformat())
                resposta, quando = st.session_state.get("inferencia", (None, None))
                if resposta and resposta.get("local_id") == escolhido["local_id"]:
                    i1, i2, i3, i4 = st.columns(4)
                    i1.metric("Acidente com vítima", f"{resposta['score_vitima']:.3f}",
                              help="▲ risco alto" if resposta["risco_alto"] else None)
                    i2.metric("Atropelamento", "—" if resposta.get("score_atropelamento") is None
                              else f"{resposta['score_atropelamento']:.3f}")
                    i3.metric("Versão do modelo", f"v{resposta['versao_modelo']}")
                    i4.metric("Calculado em", data_hora(quando, "%d/%m %H:%M:%S"))
                    st.caption(f"Features de {resposta['trimestre_base']}, previsão para {resposta['trimestre_alvo']}"
                               + (". ▲ Risco alto." if resposta["risco_alto"] else "."))
                elif resposta and "erro" in resposta:
                    st.error(f"POST /score falhou: {resposta['erro']}")

# ---------- 2. Modelo e cobertura ----------
with abas[1]:
    st.subheader("Quantos locais a CTTU consegue vistoriar?")
    s1, s2 = st.columns([1, 2])
    alvo_cob = s1.radio("Alvo", list(ALVOS), format_func=ALVOS.get, horizontal=True, key="alvo_cobertura")
    k = s2.slider("Quantos locais a CTTU consegue vistoriar?", 10, 200, key="k_vistoria", label_visibility="collapsed")
    cob = cobertura(alvo_cob)
    if cob is None:
        aquecendo("cobertura")
    else:
        pontos = pd.DataFrame(cob["pontos"])
        p = pontos.set_index("k").loc[k]
        positivos = cob["locais_com_acidente_por_trimestre"]
        evento = "acidente com vítima" if alvo_cob == "y_vitima" else "atropelamento"
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Locais com acidente cobertos", f"{num(p['locais_com_acidente'])} de {num(positivos)}",
                  help="Média por trimestre do teste")
        m2.metric(f"Recall@{k}", pct(p["recall"]), help="Dos locais que tiveram acidente, a fração que estava na lista")
        m3.metric(f"Precisão@{k}", pct(p["precisao"]), help="Dos locais vistoriados, a fração que teve acidente")
        m4.metric(f"Teto do recall@{k}", pct(p["teto_recall"]),
                  help=f"O máximo possível com {k} vistorias: nem um ranking perfeito cobre mais que {k} locais")
        st.markdown(
            f"Vistoriando os **{k} primeiros**, a CTTU teria passado por **{num(p['locais_com_acidente'])} dos "
            f"{num(positivos)} locais** que tiveram {evento} em cada trimestre do teste "
            f"({cob['periodo_teste']}); **{pct(p['precisao'], 0)} dos vistoriados** tiveram {evento}.")
        curva = pontos.melt("k", value_vars=["recall", "teto_recall"], var_name="série", value_name="valor")
        curva["série"] = curva["série"].map({"recall": "Modelo (recall@k)", "teto_recall": "Teto (ranking perfeito)"})
        base = alt.Chart(curva).encode(
            x=alt.X("k:Q", title="locais vistoriados (k)", scale=alt.Scale(domain=[0, int(pontos["k"].max())])),
            y=alt.Y("valor:Q", title="recall@k", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("série:N", title=None, legend=alt.Legend(orient="bottom")),
            tooltip=["k", "série", alt.Tooltip("valor:Q", format=".1%")])
        regua = alt.Chart(pd.DataFrame({"k": [k]})).mark_rule(strokeDash=[4, 4]).encode(x="k:Q")
        st.altair_chart(base.mark_line() + regua, width="stretch")
        st.caption(f"Teste de {cob['periodo_teste']} ({cob['locais_por_trimestre']} locais por trimestre, prevalência "
                   f"{pct(cob['prevalencia'])}), com o modelo @champion v{cob['versao_modelo']}. Recall e precisão são "
                   "calculados em cada trimestre e depois tirada a média, como no relatório.")

    st.divider()
    st.subheader("Métricas do campeão")
    metricas = api("/metrics")
    if metricas is None:
        aquecendo("metricas")
    else:
        for m in [m for m in metricas if m["alvo"] == alvo_cob]:
            v = m["metricas"]
            st.markdown(f"**{ALVOS[m['alvo']]}** — {m['nome']} v{m['versao']}")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("PR-AUC (teste 2024)", f"{v.get('test_pr_auc', float('nan')):.3f}",
                      help=f"Prevalência {v.get('test_prevalencia', float('nan')):.3f} = PR-AUC de um ranking aleatório")
            c2.metric("Recall@50", f"{v.get('test_recall_at_50', float('nan')):.3f}")
            c3.metric("Recall@100", f"{v.get('test_recall_at_100', float('nan')):.3f}")
            c4.metric("ROC-AUC", f"{v.get('test_roc_auc', float('nan')):.3f}")
            imagens = st.columns(4)
            for coluna_img, arquivo in zip(imagens, ["matriz_confusao.png", "curva_precisao_recall.png", "curva_roc.png",
                                                     "comparacao_modelos.png"]):
                try:
                    coluna_img.image(artefato(m["run_id"], arquivo))
                except Exception:
                    coluna_img.caption(f"{arquivo} indisponível")
            try:
                comparacao = pd.read_csv(artefato(m["run_id"], "comparacao_modelos.csv"), index_col=0)
                colunas = ["pr_auc", "recall_at_50", "recall_at_100", "roc_auc", "cv_temporal_pr_auc_mean",
                           "cv_estratificado_pr_auc_mean"]
                comparacao = comparacao[colunas].astype(float)
                st.dataframe(comparacao.round(3), width="stretch")
                diferenca = (comparacao["cv_temporal_pr_auc_mean"] - comparacao["cv_estratificado_pr_auc_mean"]).mean()
                st.caption(
                    "Validação 2023. A escolha do modelo usa a validação cruzada temporal (cv_temporal), que treina "
                    "sempre no passado e valida no trimestre seguinte. O k-fold estratificado (cv_estratificado) é só "
                    f"contraste: aqui ele fica em média {num(diferenca, 3)} abaixo do temporal, pela diferença de "
                    "prevalência entre as linhas misturadas de 2021–2022 e os trimestres de 2022 que validam os folds, "
                    "não por vazamento (relatório, Seção 3.1; notebooks/02_preparacao_features.ipynb).")
            except Exception:
                st.caption("Comparação entre modelos indisponível.")

# ---------- 3. Operação ----------
with abas[2]:
    st.subheader("Saúde da solução")
    saude = api("/health")
    if saude is None:
        aquecendo(FALTAS["api"])
    else:
        st.json(saude)
    st.markdown("**Serviços (viario/status/#)**")
    if dados_mqtt["status"]:
        st.dataframe(pd.DataFrame(dados_mqtt["status"].values()), hide_index=True, width="stretch")
    else:
        aquecendo(FALTAS["status"])
    st.markdown("**Última execução de cada DAG**")
    execucoes = ultimas_execucoes()
    if execucoes is None:
        aquecendo(FALTAS["airflow"])
    else:
        st.dataframe(execucoes, hide_index=True, width="stretch")
    st.markdown("**Modelo em uso**")
    modelos = api("/modelo")
    if modelos is None:
        aquecendo("modelo")
    else:
        st.dataframe(pd.DataFrame(modelos), hide_index=True, width="stretch")

    st.subheader("Telemetria do módulo veicular (viario/telemetria)")

    @st.fragment(run_every="5s")
    def telemetria():
        passagens = pd.DataFrame(list(dados_mqtt["telemetria"]))
        if passagens.empty:
            aquecendo(FALTAS["telemetria"])
            return
        nomes = nomes_locais()
        passagens["Local"] = passagens["local_id"].map(nomes).fillna(passagens["local_id"])
        por_local = (passagens.groupby(["Local", "local_id"], as_index=False)
                     .agg(**{"Velocidade média (km/h)": ("velocidade_kmh", "mean"), "Passagens": ("velocidade_kmh", "size"),
                             "Frenagens bruscas": ("frenagem_brusca", "sum")}).round(1))
        por_local = por_local[[c for c in por_local.columns if c != "local_id"] + ["local_id"]]
        st.metric("Passagens recebidas nesta sessão", len(passagens))
        # Altair: o st.bar_chart corta os nomes longos (bairro · logradouro) no eixo
        st.altair_chart(alt.Chart(por_local).mark_bar().encode(
            x=alt.X("Velocidade média (km/h):Q"),
            y=alt.Y("Local:N", title=None, sort="-x", axis=alt.Axis(labelLimit=600)),
            tooltip=["Local", "Velocidade média (km/h)", "Passagens", "Frenagens bruscas"]), width="stretch")
        st.dataframe(por_local, hide_index=True, width="stretch")
        recentes = passagens.tail(10).iloc[::-1].rename(columns={
            "device_id": "Dispositivo", "timestamp": "Horário", "velocidade_kmh": "Velocidade (km/h)",
            "frenagem_brusca": "Frenagem brusca"})
        recentes["Horário"] = recentes["Horário"].map(lambda t: data_hora(t, "%d/%m/%Y %H:%M:%S"))
        st.dataframe(recentes[[c for c in recentes.columns if c != "local_id"] + ["local_id"]], hide_index=True,
                     width="stretch")

    telemetria()

    st.subheader("Indicadores do Projeto 6 (atropelamento e usuários vulneráveis)")
    indicadores = api("/indicadores")
    if indicadores is None:
        aquecendo("features")
    else:
        ind = pd.DataFrame(indicadores).set_index("ano")
        ind.index = ind.index.astype(str)  # ano como texto: o eixo mostrava "2,015"
        st.metric("Acidentes 2015–2024", num(ind["acidentes"].sum()))
        g1, g2 = st.columns(2)
        g1.markdown("**Atropelamentos com vítima e vítimas fatais por ano**")
        barras = (ind[["vitimas_fatais", "atropelamentos_com_vitima"]]
                  .rename(columns={"atropelamentos_com_vitima": "Atropelamentos com vítima", "vitimas_fatais": "Vítimas fatais"})
                  .reset_index().melt("ano", var_name="série", value_name="valor"))
        # Altair em vez de st.bar_chart: a legenda do st.bar_chart corta "Atropelamentos com vítima"
        g1.altair_chart(alt.Chart(barras).mark_bar().encode(
            x=alt.X("ano:N", title=None),
            y=alt.Y("valor:Q", title=None, stack=True),
            color=alt.Color("série:N", title=None, sort=["Vítimas fatais", "Atropelamentos com vítima"],
                            legend=alt.Legend(orient="bottom", labelLimit=0)),
            tooltip=["ano", "série", "valor"]), width="stretch")
        g2.markdown("**Acidentes com usuário vulnerável envolvido (% dos acidentes do ano)**")
        g2.line_chart(ind[["com_pedestre", "com_ciclista", "com_moto"]].div(ind["acidentes"], axis=0).mul(100).round(1)
                      .rename(columns={"com_pedestre": "Pedestre", "com_ciclista": "Ciclista", "com_moto": "Moto"}))
        st.caption("Contagens de chamados da CTTU, que podem divergir dos relatórios oficiais; 2015 só tem dados a partir de junho; "
                   "a queda de volume a partir de 2020 é do registro, não necessariamente dos sinistros.")
