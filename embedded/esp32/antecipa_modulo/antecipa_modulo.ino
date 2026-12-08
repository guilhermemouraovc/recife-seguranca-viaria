// Antecipa Recife: módulo de telemetria (ESP32). Contrato em ARCHITECTURE.md, seção 8.
//
// A cada 2 s publica uma passagem em viario/telemetria com o mesmo payload do simulador
// (embedded/simulador/simulador.py), que é o que o ingestor (src/ingestao/telemetria.py) exige:
//   {"device_id","local_id","lat","lon","timestamp","velocidade_kmh","frenagem_brusca"}
// e mantém viario/status/<DEVICE_ID> como em src/comum/mqtt.py: "online" retido ao conectar,
// "offline" retido como last will.
//
// Placa: ESP32 Dev Module (core esp32 da Espressif). Biblioteca: PubSubClient.
// Credenciais e local fixo em secrets.h (copie secrets.h.example; secrets.h está no .gitignore).

#include <WiFi.h>
#include <PubSubClient.h>
#include <time.h>

#include "secrets.h"

// ---------- Parâmetros ----------
#define PINO_VELOCIDADE   34       // cursor do potenciômetro (ADC1; só entrada)
#define AMOSTRAS_ADC      8        // média de 8 leituras para tirar o ruído do ADC
#define VELOCIDADE_MAX    120.0f   // 0–4095 do ADC vira 0–120 km/h
#define INTERVALO_MS      2000UL   // uma passagem a cada 2 s
#define RECONEXAO_MS      5000UL   // espera entre tentativas de Wi-Fi e MQTT

// Queda de velocidade, em km/h por segundo, acima da qual a passagem é frenagem brusca.
// 15 km/h/s (~0,42 g) é um ponto de partida: precisa de calibração na bancada e no veículo.
#define LIMIAR_FRENAGEM   15.0f

#define TOPICO_TELEMETRIA "viario/telemetria"
#define TOPICO_STATUS     "viario/status/" DEVICE_ID

// Qualquer horário antes disso significa que o NTP ainda não respondeu (o relógio começa em 1970).
#define EPOCA_VALIDA      1700000000L

WiFiClient wifi;
PubSubClient mqtt(wifi);

unsigned long ultimaPassagem = 0;
unsigned long ultimaTentativaWifi = 0;
unsigned long ultimaTentativaMqtt = 0;
float velocidadeAnterior = -1.0f;   // negativa até a primeira leitura
unsigned long momentoAnterior = 0;

// ---------- Horário ----------

// Escreve o horário UTC em ISO 8601 ("%Y-%m-%dT%H:%M:%SZ"). Devolve false se o NTP ainda
// não sincronizou: nesse caso não há timestamp com fuso e o ingestor descartaria a mensagem.
bool horarioUtc(char *saida, size_t tamanho) {
  time_t agora = time(nullptr);
  if (agora < EPOCA_VALIDA) return false;
  struct tm utc;
  gmtime_r(&agora, &utc);
  return strftime(saida, tamanho, "%Y-%m-%dT%H:%M:%SZ", &utc) > 0;
}

// ---------- Velocidade ----------

// Lê a velocidade em km/h. Na bancada vem do potenciômetro no GPIO 34.
// No veículo, troque o corpo desta função pela leitura CAN/OBD-II: pedido do PID 0x0D
// (Vehicle speed, modo 01) pelo transceptor SN65HVD230 (TWAI do ESP32 em CTX/CRX = GPIO 5/4);
// a resposta é um byte, já em km/h.
float lerVelocidadeKmh() {
  uint32_t soma = 0;
  for (int i = 0; i < AMOSTRAS_ADC; i++) {
    soma += analogRead(PINO_VELOCIDADE);
  }
  float media = soma / (float)AMOSTRAS_ADC;
  return media * VELOCIDADE_MAX / 4095.0f;
}

// ---------- Conexões ----------

void conectarWifi() {
  Serial.printf("Wi-Fi: conectando em %s\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

// Reconecta o Wi-Fi sem travar o loop: uma tentativa a cada RECONEXAO_MS.
void manterWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  unsigned long agora = millis();
  if (agora - ultimaTentativaWifi < RECONEXAO_MS) return;
  ultimaTentativaWifi = agora;
  Serial.println("Wi-Fi: fora do ar, tentando de novo");
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

// Monta o status no formato de src/comum/mqtt.py: {"servico","status","timestamp"}.
bool montarStatus(char *saida, size_t tamanho, const char *status) {
  char ts[25];
  if (!horarioUtc(ts, sizeof(ts))) return false;
  int n = snprintf(saida, tamanho, "{\"servico\":\"%s\",\"status\":\"%s\",\"timestamp\":\"%s\"}",
                   DEVICE_ID, status, ts);
  return n > 0 && (size_t)n < tamanho;
}

// Conecta no broker com usuário e senha (o mosquitto não aceita anônimo) e last will "offline"
// retido. Só tenta depois do NTP: o will é fixado no connect e precisa de timestamp válido.
void manterMqtt() {
  if (mqtt.connected() || WiFi.status() != WL_CONNECTED) return;
  unsigned long agora = millis();
  if (agora - ultimaTentativaMqtt < RECONEXAO_MS) return;
  ultimaTentativaMqtt = agora;

  char offline[128], online[128];
  if (!montarStatus(offline, sizeof(offline), "offline")) {
    Serial.println("MQTT: aguardando horário do NTP para conectar");
    return;
  }
  Serial.printf("MQTT: conectando em %s:%d\n", MQTT_HOST, MQTT_PORT);
  if (mqtt.connect(DEVICE_ID, MQTT_USER, MQTT_PASS, TOPICO_STATUS, 1, true, offline)) {
    Serial.println("MQTT: conectado");
    if (montarStatus(online, sizeof(online), "online")) {
      mqtt.publish(TOPICO_STATUS, online, true);  // retido, como o online dos serviços
    }
  } else {
    // -4 tempo esgotado, -2 sem conexão TCP, 4 usuário/senha errados, 5 não autorizado.
    Serial.printf("MQTT: falhou (estado %d)\n", mqtt.state());
  }
}

// ---------- Passagem ----------

void publicarPassagem() {
  unsigned long agora = millis();
  float velocidade = lerVelocidadeKmh();

  // Frenagem brusca: queda de velocidade por segundo desde a leitura anterior.
  bool frenagem = false;
  if (velocidadeAnterior >= 0.0f) {
    float dt = (agora - momentoAnterior) / 1000.0f;
    if (dt > 0.0f && (velocidadeAnterior - velocidade) / dt > LIMIAR_FRENAGEM) frenagem = true;
  }
  velocidadeAnterior = velocidade;
  momentoAnterior = agora;

  char ts[25];
  if (!horarioUtc(ts, sizeof(ts))) {
    Serial.println("Passagem descartada: sem horário do NTP (o ingestor exige timestamp com fuso)");
    return;
  }
  if (!mqtt.connected()) {
    Serial.println("Passagem descartada: broker fora do ar");
    return;
  }

  // Mesmo payload do simulador. DEVICE_ID e LOCAL_ID vêm do secrets.h e não podem ter aspas.
  char payload[256];
  int n = snprintf(payload, sizeof(payload),
                   "{\"device_id\":\"%s\",\"local_id\":\"%s\",\"lat\":%.6f,\"lon\":%.6f,"
                   "\"timestamp\":\"%s\",\"velocidade_kmh\":%.1f,\"frenagem_brusca\":%s}",
                   DEVICE_ID, LOCAL_ID, (double)LOCAL_LAT, (double)LOCAL_LON,
                   ts, velocidade, frenagem ? "true" : "false");
  if (n <= 0 || (size_t)n >= sizeof(payload)) {
    Serial.println("Passagem descartada: payload maior que o buffer");
    return;
  }
  bool ok = mqtt.publish(TOPICO_TELEMETRIA, payload);
  Serial.printf("%s %s\n", ok ? "Publicado:" : "Falha ao publicar:", payload);
}

// ---------- Arduino ----------

void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\nAntecipa Recife: módulo de telemetria");

  analogReadResolution(12);                       // 0–4095
  analogSetPinAttenuation(PINO_VELOCIDADE, ADC_11db);  // faixa até ~3,3 V

  conectarWifi();
  // Relógio em UTC (sem fuso nem horário de verão): o timestamp sai com "Z".
  configTime(0, 0, "a.st1.ntp.br", "pool.ntp.org");

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);  // o padrão de 256 bytes fica curto para payload + cabeçalho
}

void loop() {
  manterWifi();
  manterMqtt();
  mqtt.loop();

  if (millis() - ultimaPassagem >= INTERVALO_MS) {
    ultimaPassagem = millis();
    publicarPassagem();
  }
}
