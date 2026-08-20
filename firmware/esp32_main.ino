/*
 * Прошивка ESP32 для IoT-системи управління сходженням тіста.
 *
 * Реалізує:
 *   - підключення до Wi-Fi
 *   - зчитування з 4 типів датчиків:
 *       DHT22  → температура повітря та вологість
 *       DS18B20 → температура тіста (OneWire)
 *       HX711  → вага (тензодатчик)
 *       HC-SR04 → відстань для розрахунку об'єму
 *   - надсилання даних JSON-пакетом по HTTP POST до сервера
 *
 * Тестовано в симуляторі Wokwi: https://wokwi.com
 *
 * Розпіновка:
 *   DHT22.DATA  → GPIO 15
 *   DS18B20     → GPIO 4 (з резистором 4.7 кОм до VCC)
 *   HX711.DT    → GPIO 18
 *   HX711.SCK   → GPIO 19
 *   HC-SR04.TRIG→ GPIO 5
 *   HC-SR04.ECHO→ GPIO 17
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include "HX711.h"

// ===== Налаштування Wi-Fi =====
const char* WIFI_SSID = "Wokwi-GUEST";   // у Wokwi працює без пароля
const char* WIFI_PASS = "";
const char* SERVER_URL = "http://10.0.0.2:5000/api/sensor_data";  // адреса host-машини
const char* DEVICE_ID  = "esp32-dough-01";

// ===== Піни =====
#define DHT_PIN     15
#define DHT_TYPE    DHT22
#define ONEWIRE_PIN 4
#define HX711_DT    18
#define HX711_SCK   19
#define TRIG_PIN    5
#define ECHO_PIN    17

// ===== Геометрія ємності для розрахунку об'єму =====
const float BASE_AREA_CM2 = 78.5;   // площа основи (діаметр 10 см)
const float H_MAX_CM      = 20.0;   // висота ємності

// ===== Об'єкти датчиків =====
DHT dht(DHT_PIN, DHT_TYPE);
OneWire oneWire(ONEWIRE_PIN);
DallasTemperature ds18b20(&oneWire);
HX711 scale;

unsigned long lastSend = 0;
const unsigned long SEND_INTERVAL_MS = 2000;
unsigned long startTime = 0;


void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n=== DoughIoT ESP32 starting ===");

    // Wi-Fi
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.print("Connecting to Wi-Fi");
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWi-Fi OK, IP: " + WiFi.localIP().toString());

    // Датчики
    dht.begin();
    ds18b20.begin();

    scale.begin(HX711_DT, HX711_SCK);
    scale.set_scale(2280.f);   // калібровочний коефіцієнт
    scale.tare();              // нуль

    pinMode(TRIG_PIN, OUTPUT);
    pinMode(ECHO_PIN, INPUT);

    startTime = millis();
    Serial.println("Sensors initialized.");
}


float readDistanceCm() {
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);
    long duration = pulseIn(ECHO_PIN, HIGH, 30000UL);
    if (duration == 0) return H_MAX_CM;  // нічого не виявлено
    return duration * 0.0343f / 2.0f;
}


float readDoughVolume() {
    float d = readDistanceCm();
    float dough_height = H_MAX_CM - d;
    if (dough_height < 0) dough_height = 0;
    return dough_height * BASE_AREA_CM2;
}


void sendData(float tAir, float hAir, float tDough, float weight, float volume) {
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("Wi-Fi disconnected, skipping send.");
        return;
    }
    HTTPClient http;
    http.begin(SERVER_URL);
    http.addHeader("Content-Type", "application/json");

    StaticJsonDocument<256> doc;
    doc["device_id"]          = DEVICE_ID;
    doc["temperature_air"]    = tAir;
    doc["temperature_dough"]  = tDough;
    doc["humidity"]           = hAir;
    doc["weight"]             = weight;
    doc["volume"]             = volume;
    doc["elapsed_min"]        = (millis() - startTime) / 60000.0;

    String body;
    serializeJson(doc, body);

    int code = http.POST(body);
    Serial.printf("POST → %d  payload=%s\n", code, body.c_str());
    http.end();
}


void loop() {
    if (millis() - lastSend < SEND_INTERVAL_MS) return;
    lastSend = millis();

    // DHT22
    float tAir = dht.readTemperature();
    float hAir = dht.readHumidity();
    if (isnan(tAir)) tAir = 20.0;
    if (isnan(hAir)) hAir = 50.0;

    // DS18B20
    ds18b20.requestTemperatures();
    float tDough = ds18b20.getTempCByIndex(0);
    if (tDough == DEVICE_DISCONNECTED_C) tDough = tAir - 1.0;

    // HX711
    float weight = 0.0;
    if (scale.is_ready()) weight = scale.get_units(3);
    if (weight < 0) weight = 0;

    // HC-SR04 → об'єм
    float volume = readDoughVolume();

    sendData(tAir, hAir, tDough, weight, volume);
}
