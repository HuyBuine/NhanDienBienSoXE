/**
 * ETC Gate Controller - ESP32
 * Kết nối WiFi → poll /api/etc/gate-status → điều khiển servo + LED + buzzer
 *
 * Sơ đồ đấu dây:
 *   Servo SG90  → Đỏ=3.3V(hoặc Vin), Nâu=GND, Cam=GPIO13
 *   LED xanh lá → (+) GPIO26 → [220Ω] → GND
 *   LED đỏ      → (+) GPIO27 → [220Ω] → GND
 *   Buzzer      → (+) GPIO14, (-) GND
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>
#include <ESP32Servo.h>

// ─── CẤU HÌNH (sửa 3 dòng dưới trước khi nạp firmware) ──────────────────────
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
// Địa chỉ server: IP nội bộ (vd. "http://192.168.1.x:8000") hoặc ngrok tunnel
const char* NGROK_HOST    = "https://YOUR_SERVER_HOST";

// ─── CHÂN GPIO ────────────────────────────────────────────────────────────────
const int PIN_SERVO = 13;
const int PIN_LED_G = 26;   // LED xanh = mở cổng
const int PIN_LED_R = 27;   // LED đỏ   = đóng cổng
const int PIN_BUZZ  = 14;   // buzzer duy nhất

// ─── SERVO ────────────────────────────────────────────────────────────────────
Servo gateServo;
const int SERVO_CLOSE = 0;
const int SERVO_OPEN  = 90;

// ─── TRẠNG THÁI ───────────────────────────────────────────────────────────────
String lastTimestamp = "";
unsigned long gateOpenAt = 0;
const unsigned long GATE_OPEN_MS = 7000;
bool busy = false;  // khóa xử lý trong khi đang mở/từ chối cổng

// ─── SETUP ────────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);

  pinMode(PIN_LED_G, OUTPUT);
  pinMode(PIN_LED_R, OUTPUT);
  pinMode(PIN_BUZZ,  OUTPUT);

  digitalWrite(PIN_LED_G, LOW);
  digitalWrite(PIN_LED_R, LOW);   // mặc định tắt hết
  digitalWrite(PIN_BUZZ,  LOW);

  gateServo.attach(PIN_SERVO);
  gateServo.write(SERVO_CLOSE);

  Serial.print("Đang kết nối WiFi");
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.println("\nWiFi kết nối! IP: " + WiFi.localIP().toString());

  // Nháy LED xanh 3 lần báo sẵn sàng
  for (int i = 0; i < 3; i++) {
    digitalWrite(PIN_LED_G, HIGH);
    delay(150);
    digitalWrite(PIN_LED_G, LOW);
    delay(150);
  }
}


// ─── LOOP ─────────────────────────────────────────────────────────────────────
void loop() {
  if (gateOpenAt > 0 && millis() - gateOpenAt >= GATE_OPEN_MS) {
    closeGate();
    gateOpenAt = 0;
  }

  if (WiFi.status() == WL_CONNECTED) {
    if (!busy) checkGateStatus();  // bỏ qua nếu đang xử lý
  } else {
    Serial.println("Mất WiFi, đang kết nối lại...");
    WiFi.reconnect();
  }

  delay(600);
}

// ─── HÀM POLL API ─────────────────────────────────────────────────────────────
void checkGateStatus() {
  WiFiClientSecure client;
  client.setInsecure();
  HTTPClient http;
  String url = String(NGROK_HOST) + "/api/etc/gate-status";

  http.begin(client, url);
  http.addHeader("ngrok-skip-browser-warning", "true");
  http.setTimeout(5000);
  int code = http.GET();

  if (code == 200) {
    String body = http.getString();
    StaticJsonDocument<256> doc;
    DeserializationError err = deserializeJson(doc, body);

    if (!err) {
      String action    = doc["action"]    | "close";
      String timestamp = doc["timestamp"] | "";

      if (timestamp != lastTimestamp && timestamp != "") {
        lastTimestamp = timestamp;
        Serial.println("Lệnh mới: " + action + " | " + timestamp);

        if (action == "open") {
          openGate();
          gateOpenAt = millis();
        } else {
          rejectGate();
        }
      }
    }
  } else {
    Serial.println("HTTP error: " + String(code));
  }

  http.end();
}

// ─── MỞ CỔNG ──────────────────────────────────────────────────────────────────
void openGate() {
  busy = true;
  Serial.println(">> MỞ CỔNG");
  gateServo.write(SERVO_OPEN);
  digitalWrite(PIN_LED_R, LOW);
  digitalWrite(PIN_LED_G, HIGH);
  buzzSuccess();
}

// ─── ĐÓNG CỔNG ────────────────────────────────────────────────────────────────
void closeGate() {
  Serial.println(">> ĐÓNG CỔNG");
  gateServo.write(SERVO_CLOSE);
  digitalWrite(PIN_LED_G, LOW);
  digitalWrite(PIN_LED_R, LOW);
  busy = false;  // mở khóa sau khi đóng cổng xong
}

// ─── BUZZER THÀNH CÔNG: 3 bíp ngắn ───────────────────────────────────────────
void buzzSuccess() {
  for (int i = 0; i < 3; i++) {
    digitalWrite(PIN_BUZZ, HIGH);
    delay(150);
    digitalWrite(PIN_BUZZ, LOW);
    delay(150);
  }
}

// ─── BUZZER THẤT BẠI: 1 bíp dài ──────────────────────────────────────────────
void buzzFail() {
  digitalWrite(PIN_BUZZ, HIGH);
  delay(600);
  digitalWrite(PIN_BUZZ, LOW);
}

// ─── TỪ CHỐI: đèn đỏ sáng + bíp dài rồi tắt sau 3 giây ──────────────────────
void rejectGate() {
  busy = true;
  digitalWrite(PIN_LED_R, HIGH);
  buzzFail();
  delay(3000);
  digitalWrite(PIN_LED_R, LOW);
  busy = false;  // mở khóa sau khi animation từ chối xong
}
