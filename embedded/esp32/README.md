# Módulo de telemetria (ESP32)

Trilha Sistemas Embarcados. Contrato e papel do módulo: `ARCHITECTURE.md`, seção 8.
Sketch: [`antecipa_modulo/`](antecipa_modulo/) (`antecipa_modulo.ino` e `secrets.h.example`).

O módulo fica associado a **um local** da solução, identificado pelo `local_id` (texto de
bairro + logradouro normalizado, `ARCHITECTURE.md` seção 3.1). Ele não tem GPS: publica as
coordenadas fixas do local onde está instalado, só porque o contrato exige `lat`/`lon`, e não
emite alerta: só mede e publica. O modelo de risco agrega essas passagens
por local × trimestre como features de telemetria (seção 3.3).

O módulo:

1. lê a velocidade (CAN/OBD-II, ou potenciômetro na bancada);
2. marca `frenagem_brusca` quando a velocidade cai rápido demais entre duas leituras;
3. publica cada passagem via MQTT no tópico `viario/telemetria`, a cada 2 s;
4. mantém o próprio status em `viario/status/<DEVICE_ID>`.

O `embedded/simulador/` publica o mesmo payload e é o que roda no `docker-compose.yml`.
O ESP32 é opcional na demonstração.

## Payload

Tópico `viario/telemetria`, JSON, uma mensagem por passagem:

```json
{
  "device_id": "bancada-01",
  "local_id": "7c0fbb1fe74c",
  "lat": -8.106500,
  "lon": -34.910500,
  "timestamp": "2026-11-16T14:03:22Z",
  "velocidade_kmh": 47.5,
  "frenagem_brusca": false
}
```

| Campo | Tipo | Origem |
|---|---|---|
| `device_id` | texto | `DEVICE_ID` em `secrets.h` |
| `local_id` | texto, 12 caracteres hex | `LOCAL_ID` em `secrets.h`, copiado da tabela `dim_local` |
| `lat` | número, graus decimais | `LOCAL_LAT` em `secrets.h`, coordenada fixa e aproximada do local |
| `lon` | número, graus decimais | `LOCAL_LON` em `secrets.h`, coordenada fixa e aproximada do local |
| `timestamp` | ISO 8601 em UTC (`%Y-%m-%dT%H:%M:%SZ`) | relógio sincronizado por NTP ao conectar no Wi-Fi |
| `velocidade_kmh` | número, 1 casa decimal | CAN/OBD-II ou potenciômetro |
| `frenagem_brusca` | booleano (`true`/`false`) | queda de velocidade acima do limiar entre leituras |

**Todos os campos são obrigatórios.** O ingestor (`src/ingestao/telemetria.py`, função `validar`)
confere cada mensagem antes de gravar na tabela `telemetria`, e descarta (com um aviso no log)
a que não tiver algum campo, tiver `local_id` fora do formato de 12 hex, `frenagem_brusca` que
não seja booleano JSON, velocidade ou coordenada fora da faixa, ou `timestamp` sem fuso. É por
isso que o sketch não publica nada antes de sincronizar o horário: sem NTP, o relógio do ESP32
começa em 1970 e não há como mandar um horário com fuso; a passagem é descartada no próprio
módulo, com uma mensagem no Serial Monitor.

## Frenagem brusca

A cada leitura (2 s), o sketch calcula a queda de velocidade por segundo desde a leitura
anterior. Se passar de `LIMIAR_FRENAGEM`, a passagem sai com `frenagem_brusca: true`.

```cpp
#define LIMIAR_FRENAGEM   15.0f   // km/h por segundo
```

15 km/h/s (cerca de 0,42 g) é um ponto de partida, não um valor medido: o limiar precisa ser
calibrado na bancada e, depois, no veículo. Na bancada, girar o potenciômetro rápido para baixo
simula a frenagem.

## Velocidade

Na bancada, a velocidade vem de um potenciômetro no GPIO 34: média de 8 leituras do ADC
(0–4095), convertida linearmente para 0–120 km/h. No veículo, troque o corpo de
`lerVelocidadeKmh()` pela leitura CAN/OBD-II do PID `0x0D` (velocidade do veículo, modo 01,
um byte já em km/h), pelo transceptor SN65HVD230. O comentário na função marca o ponto da troca.

## Status

O módulo publica em `viario/status/<DEVICE_ID>` no mesmo formato dos serviços
(`src/comum/mqtt.py`):

```json
{"servico": "bancada-01", "status": "online", "timestamp": "2026-11-16T14:03:20Z"}
```

- `"online"`, retido, a cada conexão com o broker;
- `"offline"`, retido, como *last will*: o broker publica sozinho se o módulo cair sem se
  despedir (falta de energia, Wi-Fi fora).

Com isso o módulo aparece na aba **Saúde da solução** do dashboard, junto com o simulador, o
ingestor e o próprio dashboard. Como o *last will* é fixado no momento da conexão e leva
timestamp, o sketch só conecta no broker depois do NTP.

## Credenciais

Ficam em `secrets.h`, que está no `.gitignore`. Nunca façam commit da senha do Wi-Fi nem da do
broker. Copie o modelo e preencha:

```bash
cp embedded/esp32/antecipa_modulo/secrets.h.example embedded/esp32/antecipa_modulo/secrets.h
```

```cpp
// embedded/esp32/antecipa_modulo/secrets.h  (não commitar)
#define WIFI_SSID   "nome-da-rede"
#define WIFI_PASS   "senha-do-wifi"
#define MQTT_HOST   "192.168.0.15"   // IP da máquina do docker compose, não localhost
#define MQTT_PORT   1883             // MQTT_PORT do .env
#define MQTT_USER   "viario"         // MQTT_USER do .env
#define MQTT_PASS   "..."            // MQTT_PASSWORD do .env
#define DEVICE_ID   "bancada-01"
#define LOCAL_ID    "7c0fbb1fe74c"   // primeiro ponto de embedded/simulador/rota.json
#define LOCAL_LAT   -8.1065
#define LOCAL_LON   -34.9105
```

**Abra a porta do MQTT para a rede.** Por segurança, o `docker-compose.yml` publica todas as portas
só em `127.0.0.1`, inclusive a 1883: assim, o ESP32 não alcança o broker. Para usar o módulo físico,
ponha no `.env`

```bash
MQTT_BIND=0.0.0.0
```

e rode `make up` (ou `docker compose up -d mosquitto`) para recriar o broker. Só a porta do MQTT
muda; as demais (API, dashboard, Airflow, MLflow, Postgres) continuam só na máquina. Depois da
demonstração, volte para `MQTT_BIND=127.0.0.1`.

O broker do compose não aceita conexão anônima (`docker/mosquitto/mosquitto.conf`), então
`MQTT_USER` e `MQTT_PASS` são obrigatórios. O `MQTT_HOST` é o IP da máquina que roda o
`docker compose` na rede local (no macOS, `ipconfig getifaddr en0`; no Linux, `hostname -I`;
no Windows, `ipconfig`): para o ESP32, `localhost` é ele mesmo. O ESP32 e essa máquina precisam
estar na mesma rede Wi-Fi de 2,4 GHz.

## Como compilar e gravar

1. Instale o **Arduino IDE 2**.
2. Em *Boards Manager*, instale **esp32** (da Espressif Systems).
3. Em *Library Manager*, instale **PubSubClient** (Nick O'Leary).
4. Crie o `secrets.h` (seção acima) e abra `embedded/esp32/antecipa_modulo/antecipa_modulo.ino`.
5. Em *Tools > Board*, escolha **ESP32 Dev Module** e, em *Tools > Port*, a porta USB do ESP32.
6. Clique em *Upload*. Se a gravação não começar, segure o botão BOOT da placa até aparecer
   "Connecting...".
7. Abra o **Serial Monitor em 115200**: aparecem a conexão no Wi-Fi e no broker e cada passagem
   publicada (ou o motivo do descarte).

Pela linha de comando, com o `arduino-cli` e o core `esp32:esp32` instalados:

```bash
arduino-cli compile --fqbn esp32:esp32:esp32 embedded/esp32/antecipa_modulo
arduino-cli upload  --fqbn esp32:esp32:esp32 -p <porta> embedded/esp32/antecipa_modulo
```

Para conferir as mensagens pelo broker, com a solução no ar e as variáveis do `.env` no shell
(`set -a; . ./.env; set +a`):

```bash
docker compose exec mosquitto mosquitto_sub -u "$MQTT_USER" -P "$MQTT_PASSWORD" -t 'viario/#' -v
```

As passagens do módulo aparecem em `viario/telemetria` com o `device_id` dele, e o status em
`viario/status/<DEVICE_ID>`. As que o ingestor aceitou ficam na tabela `telemetria` do Postgres.

## Ligações

| Componente | Pino do componente | ESP32 |
|---|---|---|
| Potenciômetro (bancada) | extremidades | 3V3 / GND |
| Potenciômetro (bancada) | cursor | GPIO 34 (ADC) |
| SN65HVD230 (veículo) | 3V3 / GND | 3V3 / GND |
| SN65HVD230 (veículo) | CTX / CRX | GPIO 5 / GPIO 4 |

Pinos sugeridos; podem mudar, mas atualizem esta tabela junto com o código. O GPIO 34 é só de
entrada e fica no ADC1, que continua funcionando com o Wi-Fi ligado (o ADC2 não).
