"""Simula o módulo veicular publicando telemetria MQTT no formato do docs/09 (parte 2).

Serve para demonstrar o painel (aba Módulo) sem o ESP32. Percorre uma rota que passa por
trechos reais de data/contrato/trechos.json e decide o alerta com a mesma regra do firmware
(embarcados/simulacao/sketch.ino): fora de trecho = verde; dentro e até a vel. segura =
amarelo; acima = vermelho, com histerese de 3 km/h para sair do vermelho.

Todo dado sai com fonte_vel = "sim" (bancada): não misturar com medição de rua (docs/09).
O broker padrão é público e sem senha: qualquer um vê e pode publicar nesses tópicos.

    .venv/bin/python scripts/simular_modulo.py              # roda até Ctrl+C
    .venv/bin/python scripts/simular_modulo.py --hora 8     # força o horário (testar faixas)
    .venv/bin/python scripts/simular_modulo.py --acelerar 1 # carro em tempo real (padrão: 3x)
    .venv/bin/python scripts/simular_modulo.py --teste      # só a auto-checagem, sem rede
"""
import argparse
import bisect
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FUSO = timezone(timedelta(hours=-3))
HISTERESE_KMH = 3

# Rota de ida e volta seguindo o traçado das ruas (rota_ruas.json): Agamenon Magalhães do Derby
# ao Paissandu, depois Boa Vista até a Guararapes. Cruza os trechos c4, c7, c8 e encosta no c5.
# ponytail: traçado fixo gerado uma vez pelo OSRM; gerar de novo se os trechos mudarem de lugar.
ROTA = [tuple(p) for p in json.loads((Path(__file__).with_name("rota_ruas.json")).read_text(encoding="utf-8"))["pontos"]]


def distancia_m(lat1, lon1, lat2, lon2):
    r, rad = 6371000, math.pi / 180
    dlat, dlon = (lat2 - lat1) * rad, (lon2 - lon1) * rad
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin(dlon / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def trecho_atual(trechos, lat, lon, hora):
    """Primeiro trecho cujo raio contém o ponto e que está ativo na hora ([] = dia todo)."""
    for t in trechos:
        if distancia_m(lat, lon, t["lat"], t["lon"]) <= t["raio_m"] and (not t["horas"] or hora in t["horas"]):
            return t
    return None


def decidir(trecho, vel, anterior):
    if trecho is None:
        return "verde"
    if vel > trecho["vel_segura"]:
        return "vermelho"
    if anterior == "vermelho" and vel >= trecho["vel_segura"] - HISTERESE_KMH:
        return "vermelho"
    return "amarelo"


ACUM = [0.0]  # metros percorridos até cada ponto da rota
for _a, _b in zip(ROTA, ROTA[1:]):
    ACUM.append(ACUM[-1] + distancia_m(*_a, *_b))
COMPRIMENTO = ACUM[-1]


def posicao(metros):
    """Metros andados -> ponto na rota (ida até COMPRIMENTO, depois volta), interpolando pela rua."""
    m = metros % (2 * COMPRIMENTO)
    if m > COMPRIMENTO:
        m = 2 * COMPRIMENTO - m
    i = max(0, min(bisect.bisect_right(ACUM, m) - 1, len(ROTA) - 2))
    seg = ACUM[i + 1] - ACUM[i]
    k = (m - ACUM[i]) / seg if seg else 0.0
    (a_lat, a_lon), (b_lat, b_lon) = ROTA[i], ROTA[i + 1]
    return a_lat + (b_lat - a_lat) * k, a_lon + (b_lon - a_lon) * k


def velocidade(t):
    """20..55 km/h oscilando: cruza a vel. segura de 30 km/h dentro dos trechos."""
    return round(37 + 18 * math.sin(t / 7))


def teste():
    t = {"id": "x", "lat": -8.0, "lon": -34.9, "raio_m": 200, "vel_segura": 30, "horas": [6, 7]}
    assert trecho_atual([t], -8.0, -34.9, 6) is t
    assert trecho_atual([t], -8.0, -34.9, 12) is None          # fora do horário
    assert trecho_atual([t], -8.01, -34.9, 6) is None          # ~1,1 km longe
    assert trecho_atual([{**t, "horas": []}], -8.0, -34.9, 3)  # [] = dia todo
    assert decidir(None, 80, "vermelho") == "verde"
    assert decidir(t, 31, "verde") == "vermelho"
    assert decidir(t, 28, "vermelho") == "vermelho"            # histerese
    assert decidir(t, 26, "vermelho") == "amarelo"
    assert posicao(0) == ROTA[0]
    assert distancia_m(*posicao(COMPRIMENTO), *ROTA[-1]) < 1                # fim da ida
    assert distancia_m(*posicao(2 * COMPRIMENTO - 1), *ROTA[0]) < 2          # volta ao início
    meio = posicao(COMPRIMENTO / 2)                                          # cai em cima da rua
    assert min(distancia_m(*meio, *p) for p in ROTA) < 60
    print("ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", default="broker.hivemq.com")
    ap.add_argument("--porta", type=int, default=1883)
    ap.add_argument("--modulo", default="sim-painel")
    ap.add_argument("--hora", type=int, help="força a hora 0-23 (padrão: hora atual de Recife)")
    ap.add_argument("--acelerar", type=float, default=3, help="multiplica o avanço na rota (1 = tempo real)")
    ap.add_argument("--teste", action="store_true")
    args = ap.parse_args()
    if args.teste:
        return teste()

    import paho.mqtt.client as mqtt

    dados = json.loads((ROOT / "data" / "contrato" / "trechos.json").read_text(encoding="utf-8"))
    base = f"p6g3/modulo/{args.modulo}"
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{args.modulo}-{int(time.time())}")
    cli.will_set(f"{base}/status", "offline", qos=1, retain=True)
    cli.connect(args.broker, args.porta, keepalive=30)
    cli.loop_start()
    cli.publish(f"{base}/status", "online", qos=1, retain=True)
    print(f"publicando em {args.broker}: {base}/telemetria|alerta|status (Ctrl+C para parar)")

    nivel, inicio, andado = "verde", time.time(), 0.0
    try:
        while True:
            agora = datetime.now(FUSO)
            t = time.time() - inicio
            vel = velocidade(t)
            andado += vel / 3.6 * args.acelerar  # 1 s por volta do laço
            lat, lon = posicao(andado)
            hora = agora.hour if args.hora is None else args.hora
            trecho = trecho_atual(dados["trechos"], lat, lon, hora)
            novo = decidir(trecho, vel, nivel)
            msg = {"ts": agora.isoformat(timespec="seconds"), "lat": round(lat, 5), "lon": round(lon, 5),
                   "vel": vel, "fonte_vel": "sim", "trecho": trecho["id"] if trecho else None,
                   "alerta": novo, "versao_trechos": dados["versao"]}
            payload = json.dumps(msg)
            if novo != nivel:
                cli.publish(f"{base}/alerta", payload, qos=1)
            nivel = novo
            cli.publish(f"{base}/telemetria", payload, qos=0)
            print(f"{msg['ts'][11:19]}  {vel:3d} km/h  {msg['trecho'] or '-':4}  {novo}")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        cli.publish(f"{base}/status", "offline", qos=1, retain=True).wait_for_publish(3)
        cli.loop_stop()
        cli.disconnect()


if __name__ == "__main__":
    main()
