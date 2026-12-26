/*
 * PurrWatch Nano 2 node configuration example.
 *
 * Copy this file to purrwatch_config.h in the same directory and fill in the
 * real values. purrwatch_config.h is intentionally not committed because it
 * contains the Wi-Fi password of the test hotspot.
 */
#ifndef PURRWATCH_CONFIG_H
#define PURRWATCH_CONFIG_H

/* 2.4 GHz hotspot that both the laptop and the board join. */
#define PURRWATCH_WIFI_SSID "YOUR_WIFI_SSID"
#define PURRWATCH_WIFI_PASSWORD "YOUR_WIFI_PASSWORD"

/* IPv4 address of the laptop on that hotspot (NOT 127.0.0.1). */
#define PURRWATCH_MQTT_HOST "192.168.43.1"
#define PURRWATCH_MQTT_PORT 1883

/* Node identity and MQTT topic prefix from docs/contracts/mqtt_topics.md. */
#define PURRWATCH_NODE_ID "env-01"
#define PURRWATCH_TOPIC_PREFIX "pet"

/*
 * SNTP server used only for telemetry timestamps. The board has no battery
 * backed RTC; while SNTP is not yet synced the N5 payload omits ts_ms and the
 * backend falls back to server receive time (never a boot-clock Unix value).
 */
#define PURRWATCH_NTP_SERVER_IP "203.107.6.88"
#define PURRWATCH_NTP_SERVER_IP2 "119.29.28.28"
#define PURRWATCH_NTP_TIMEOUT_MS 1500
#define PURRWATCH_TIME_RETRY_MS 60000U

/* Sampling schedule. */
#define PURRWATCH_NORMAL_INTERVAL_MS 1000U
#define PURRWATCH_FOCUS_INTERVAL_MS 200U
#define PURRWATCH_STATUS_INTERVAL_MS 10000U
#define PURRWATCH_MAX_FOCUS_DURATION_S 300.0f
#define PURRWATCH_MQTT_KEEPALIVE_S 30U

#endif /* PURRWATCH_CONFIG_H */
