/*
 * PurrWatch sensor node: BearPi-HM Nano 2 (WS63E, OpenHarmony mini) + E53_IA1.
 *
 * Data path:
 *   SHT30 (I2C1, GPIO16 SDA / GPIO15 SCL, address 0x44)
 *     -> sensor_service (CRC + conversion)
 *     -> MQTT telemetry: pet/sensor/{node}/telemetry
 *   MQTT status:  pet/sensor/{node}/status  (QoS1, retained, LWT offline)
 *   MQTT command: pet/sensor/{node}/cmd/sampling (QoS1 subscription)
 *
 * MQTT transport uses the small local client in pw_mqtt.c (MQTT 3.1.1 over
 * lwIP sockets). The prebuilt iot_link mqtt_al layer blocked for ~1 s per
 * publish on this SDK, which prevented 1 Hz and 5 Hz sampling.
 *
 * Sampling: normal 1 Hz, focus 5 Hz (200 ms), focus auto-expires after
 * duration_s (clamped to PURRWATCH_MAX_FOCUS_DURATION_S) and a normal command
 * cancels it immediately. The node has no weighing hardware yet, so
 * food_g/water_g are sent as JSON null.
 *
 * Telemetry ts_ms uses SNTP (if the hotspot has internet) plus monotonic
 * uptime. Without SNTP the local gettimeofday clock is reported instead.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "cmsis_os2.h"
#include "ohos_init.h"

#include "cJSON.h"

#include "purrwatch_config.h"
#include "pw_mqtt.h"
#include "pw_net.h"
#include "sensor_service.h"
#include "sensor_transport.h"

#ifndef PURRWATCH_TOPIC_PREFIX
#define PURRWATCH_TOPIC_PREFIX "pet"
#endif
#ifndef PURRWATCH_NORMAL_INTERVAL_MS
#define PURRWATCH_NORMAL_INTERVAL_MS 1000U
#endif
#ifndef PURRWATCH_FOCUS_INTERVAL_MS
#define PURRWATCH_FOCUS_INTERVAL_MS 200U
#endif
#ifndef PURRWATCH_STATUS_INTERVAL_MS
#define PURRWATCH_STATUS_INTERVAL_MS 10000U
#endif
#ifndef PURRWATCH_MAX_FOCUS_DURATION_S
#define PURRWATCH_MAX_FOCUS_DURATION_S 300.0f
#endif
#ifndef PURRWATCH_MQTT_KEEPALIVE_S
#define PURRWATCH_MQTT_KEEPALIVE_S 30U
#endif
#ifndef PURRWATCH_NTP_TIMEOUT_MS
#define PURRWATCH_NTP_TIMEOUT_MS 1500U
#endif
#ifndef PURRWATCH_LOOP_DELAY_MS
#define PURRWATCH_LOOP_DELAY_MS 20U
#endif
#ifndef PURRWATCH_RETRY_DELAY_MS
#define PURRWATCH_RETRY_DELAY_MS 2000U
#endif
#ifndef PURRWATCH_TIME_RETRY_MS
#define PURRWATCH_TIME_RETRY_MS 60000U
#endif

#define PW_TASK_STACK_SIZE (1024U * 16U)
#define PW_TASK_PRIO osPriorityNormal
#define PW_TOPIC_LEN 112U
#define PW_PAYLOAD_LEN 288U
#define PW_CMD_PAYLOAD_MAX 256U

static char g_topic_telemetry[PW_TOPIC_LEN];
static char g_topic_status[PW_TOPIC_LEN];
static char g_topic_cmd[PW_TOPIC_LEN];

/* Strings referenced by the MQTT engine must outlive the connect call. */
static char g_client_id[64];
static char g_will_buf[192];
static pw_mqtt_t g_mqtt;

static volatile int g_focus_mode = 0;
static volatile int g_mode_changed = 0;
static volatile uint32_t g_focus_deadline_ms = 0;

static const char *ModeName(void)
{
    return g_focus_mode ? "focus" : "normal";
}

static int BuildStatusJson(char *buf, size_t buf_len, int online)
{
    unsigned long long ts = (unsigned long long)PwEpochMs();
    int n = snprintf(buf, buf_len,
                     "{\"node_id\":\"%s\",\"ts_ms\":%llu,\"online\":%s}",
                     PURRWATCH_NODE_ID, ts, online ? "true" : "false");
    return (n > 0 && (size_t)n < buf_len) ? n : -1;
}

static int BuildTelemetryJson(char *buf, size_t buf_len, float temperature_c,
                              float humidity_pct, const char *sampling_mode)
{
    unsigned long long ts = (unsigned long long)PwEpochMs();
    int n = snprintf(buf, buf_len,
                     "{\"node_id\":\"%s\",\"ts_ms\":%llu,\"food_g\":null,\"water_g\":null,"
                     "\"temp_c\":%.2f,\"humidity\":%.2f,\"sampling_mode\":\"%s\"}",
                     PURRWATCH_NODE_ID, ts, (double)temperature_c, (double)humidity_pct,
                     sampling_mode);
    return (n > 0 && (size_t)n < buf_len) ? n : -1;
}

static int PublishMessage(const char *topic, char *payload, int payload_len, int qos, int retain)
{
    if (payload_len <= 0) {
        return -1;
    }
    return PwMqttPublish(&g_mqtt, topic, payload, payload_len, qos, retain);
}

static int PublishStatus(int online)
{
    char payload[192];
    int len = BuildStatusJson(payload, sizeof(payload), online);

    if (len < 0) {
        printf("[PW] status JSON too long\n");
        return -1;
    }
    return PublishMessage(g_topic_status, payload, len, 1, 1);
}

/* Called by PwMqttPoll in the main task while servicing inbound packets. */
static void OnSamplingCommand(const char *topic, const uint8_t *payload_bytes, int payload_len)
{
    char payload[PW_CMD_PAYLOAD_MAX];
    int len = payload_len;
    cJSON *root;
    cJSON *mode_item;
    double duration_s;
    int duration_ms;

    (void)topic;
    if (payload_bytes == NULL || len <= 0) {
        return;
    }
    if ((size_t)len >= sizeof(payload)) {
        printf("[PW] cmd ignored: invalid payload length %d\n", len);
        return;
    }
    memcpy(payload, payload_bytes, (size_t)len);
    payload[len] = '\0';

    root = cJSON_Parse(payload);
    if (root == NULL) {
        printf("[PW] cmd ignored: invalid JSON\n");
        return;
    }
    mode_item = cJSON_GetObjectItemCaseSensitive(root, "mode");
    if (!cJSON_IsString(mode_item) || mode_item->valuestring == NULL) {
        printf("[PW] cmd ignored: missing string mode\n");
        cJSON_Delete(root);
        return;
    }

    if (strcmp(mode_item->valuestring, "normal") == 0) {
        g_focus_mode = 0;
        g_mode_changed = 1;
        printf("[PW] cmd: normal mode requested\n");
    } else if (strcmp(mode_item->valuestring, "focus") == 0) {
        cJSON *duration_item = cJSON_GetObjectItemCaseSensitive(root, "duration_s");
        if (!cJSON_IsNumber(duration_item)) {
            printf("[PW] cmd ignored: focus requires numeric duration_s\n");
            cJSON_Delete(root);
            return;
        }
        duration_s = duration_item->valuedouble;
        if (!(duration_s > 0.0)) {
            printf("[PW] cmd ignored: duration_s must be positive\n");
            cJSON_Delete(root);
            return;
        }
        if (duration_s > (double)PURRWATCH_MAX_FOCUS_DURATION_S) {
            duration_s = (double)PURRWATCH_MAX_FOCUS_DURATION_S;
            printf("[PW] cmd: duration clamped to %d ms\n",
                   (int)(PURRWATCH_MAX_FOCUS_DURATION_S * 1000.0f));
        }
        duration_ms = (int)(duration_s * 1000.0 + 0.5);
        if (duration_ms <= 0) {
            duration_ms = 1;
        }
        g_focus_deadline_ms = PwUptimeMs() + (uint32_t)duration_ms;
        g_focus_mode = 1;
        g_mode_changed = 1;
        printf("[PW] cmd: focus mode for %d ms\n", duration_ms);
    } else {
        printf("[PW] cmd ignored: unknown mode \"%s\"\n", mode_item->valuestring);
    }
    cJSON_Delete(root);
}

static void PublishTelemetry(const sensor_sample_t *sample)
{
    char payload[PW_PAYLOAD_LEN];
    int len = BuildTelemetryJson(payload, sizeof(payload), sample->temperature_c,
                                 sample->humidity_pct, ModeName());
    int rc;

    if (len < 0) {
        printf("[PW] telemetry JSON too long\n");
        return;
    }
    rc = PublishMessage(g_topic_telemetry, payload, len, 0, 0);
    if (rc != 0) {
        printf("[PW] telemetry publish failed rc=%d\n", rc);
        return;
    }
    printf("[PW] tx seq=%lu mode=%s T_cx100=%d RH_cx100=%d\n",
           (unsigned long)sample->seq, ModeName(),
           (int)(sample->temperature_c * 100.0f + ((sample->temperature_c >= 0.0f) ? 0.5f : -0.5f)),
           (int)(sample->humidity_pct * 100.0f + ((sample->humidity_pct >= 0.0f) ? 0.5f : -0.5f)));
}

static int ConnectBroker(void)
{
    int will_len;

    (void)snprintf(g_client_id, sizeof(g_client_id), "purrwatch-%s", PURRWATCH_NODE_ID);
    will_len = BuildStatusJson(g_will_buf, sizeof(g_will_buf), 0);
    if (will_len < 0) {
        printf("[PW] mqtt: will JSON too long\n");
        return -1;
    }

    if (PwMqttConnect(&g_mqtt, PURRWATCH_MQTT_HOST, (uint16_t)PURRWATCH_MQTT_PORT, g_client_id,
                      g_topic_status, g_will_buf, (uint32_t)PURRWATCH_MQTT_KEEPALIVE_S) != 0) {
        printf("[PW] mqtt: connect to %s:%d failed\n", PURRWATCH_MQTT_HOST, (int)PURRWATCH_MQTT_PORT);
        return -1;
    }
    if (PwMqttSubscribe(&g_mqtt, g_topic_cmd, 1, OnSamplingCommand) != 0) {
        printf("[PW] mqtt: subscribe %s failed\n", g_topic_cmd);
        PwMqttDisconnect(&g_mqtt);
        return -1;
    }
    if (PublishStatus(1) != 0) {
        printf("[PW] mqtt: online status publish failed\n");
        PwMqttDisconnect(&g_mqtt);
        return -1;
    }
    printf("[PW] mqtt: connected %s:%d as %s; online; subscribed %s\n",
           PURRWATCH_MQTT_HOST, (int)PURRWATCH_MQTT_PORT, g_client_id, g_topic_cmd);
    return 0;
}

static void DisconnectBroker(void)
{
    PwMqttDisconnect(&g_mqtt);
}

static void TrySyncTime(void)
{
#ifdef PURRWATCH_NTP_SERVER_IP
    if (PwTimeSync(PURRWATCH_NTP_SERVER_IP, PURRWATCH_NTP_TIMEOUT_MS) == 0) {
        return;
    }
#endif
#ifdef PURRWATCH_NTP_SERVER_IP2
    if (PwTimeSync(PURRWATCH_NTP_SERVER_IP2, PURRWATCH_NTP_TIMEOUT_MS) == 0) {
        return;
    }
#endif
    printf("[PW] time: SNTP unavailable; using local clock (ts_ms is not wall-clock)\n");
}

static void PurrwatchTask(void)
{
    sensor_transport_t transport;
    sensor_state_t state;
    uint32_t seq = 0;
    int sensor_ok;
    uint32_t last_time_try = 0;
    int time_attempted = 0;

    (void)snprintf(g_topic_telemetry, sizeof(g_topic_telemetry), "%s/sensor/%s/telemetry",
                   PURRWATCH_TOPIC_PREFIX, PURRWATCH_NODE_ID);
    (void)snprintf(g_topic_status, sizeof(g_topic_status), "%s/sensor/%s/status",
                   PURRWATCH_TOPIC_PREFIX, PURRWATCH_NODE_ID);
    (void)snprintf(g_topic_cmd, sizeof(g_topic_cmd), "%s/sensor/%s/cmd/sampling",
                   PURRWATCH_TOPIC_PREFIX, PURRWATCH_NODE_ID);

    printf("[PW] boot: node=%s board=BearPi-HM_Nano_2+E53_IA1 sensor=SHT30\n",
           PURRWATCH_NODE_ID);
    printf("[PW] topics: telemetry=%s status=%s cmd=%s\n",
           g_topic_telemetry, g_topic_status, g_topic_cmd);
    printf("[PW] mqtt broker=%s:%d keepalive=%us normal=%ums focus=%ums\n",
           PURRWATCH_MQTT_HOST, (int)PURRWATCH_MQTT_PORT,
           (unsigned int)PURRWATCH_MQTT_KEEPALIVE_S,
           (unsigned int)PURRWATCH_NORMAL_INTERVAL_MS,
           (unsigned int)PURRWATCH_FOCUS_INTERVAL_MS);

    sensor_ok = (sensor_board_init() == 0);
    printf("[PW] sensor: I2C init %s\n", sensor_ok ? "OK" : "FAIL");
    if (sensor_ok) {
        sensor_board_fill_transport(&transport);
        sensor_state_init(&state);
    } else {
        memset(&transport, 0, sizeof(transport));
        memset(&state, 0, sizeof(state));
    }

    for (;;) {
        uint32_t now;
        uint32_t next_sample;
        uint32_t next_status;

        /* Outer loop: Wi-Fi -> optional time seed -> broker connection. */
        if (PwNetEnsureWifi(PURRWATCH_WIFI_SSID, PURRWATCH_WIFI_PASSWORD) != 0) {
            printf("[PW] wifi not connected; retrying in %u ms\n",
                   (unsigned int)PURRWATCH_RETRY_DELAY_MS);
            osDelay(PURRWATCH_RETRY_DELAY_MS);
            continue;
        }
        now = PwUptimeMs();
        if (!PwTimeIsSynced() && (!time_attempted || (uint32_t)(now - last_time_try) >= PURRWATCH_TIME_RETRY_MS)) {
            time_attempted = 1;
            last_time_try = now;
            TrySyncTime();
        }
        if (ConnectBroker() != 0) {
            printf("[PW] mqtt not connected; retrying in %u ms\n",
                   (unsigned int)PURRWATCH_RETRY_DELAY_MS);
            osDelay(PURRWATCH_RETRY_DELAY_MS);
            continue;
        }

        now = PwUptimeMs();
        next_sample = now;
        next_status = now + PURRWATCH_STATUS_INTERVAL_MS;
        g_mode_changed = 0;

        /* Inner loop: run until the MQTT engine reports failure. */
        for (;;) {
            now = PwUptimeMs();

            if (g_focus_mode && (int32_t)(now - g_focus_deadline_ms) >= 0) {
                g_focus_mode = 0;
                g_mode_changed = 0;
                printf("[PW] focus expired -> normal\n");
            }
            if (g_mode_changed) {
                g_mode_changed = 0;
                if (g_focus_mode) {
                    next_sample = now;
                }
            }

            if ((int32_t)(now - next_sample) >= 0) {
                uint32_t interval_ms = g_focus_mode ? PURRWATCH_FOCUS_INTERVAL_MS : PURRWATCH_NORMAL_INTERVAL_MS;

                if (sensor_ok) {
                    sensor_sample_t sample;
                    int measure_rc;
                    seq++;
                    measure_rc = sensor_service_measure(&transport, sensor_board_delay_ms,
                                                        seq, now, &sample);
                    sensor_state_commit(&state, &sample);
                    if (measure_rc == 0 && sample.valid != 0U) {
                        PublishTelemetry(&sample);
                    } else {
                        printf("[PW] sensor sample seq=%lu invalid status=%s; skipped\n",
                               (unsigned long)seq, sensor_service_status_name(sample.status));
                    }
                }

                next_sample += interval_ms;
                now = PwUptimeMs();
                if ((int32_t)(now - next_sample) >= 0) {
                    next_sample = now + interval_ms;
                }
            }

            now = PwUptimeMs();
            if ((int32_t)(now - next_status) >= 0) {
                if (PublishStatus(1) != 0) {
                    printf("[PW] status heartbeat failed\n");
                    break;
                }
                next_status = now + PURRWATCH_STATUS_INTERVAL_MS;
            }

            if (PwMqttPoll(&g_mqtt, PURRWATCH_LOOP_DELAY_MS) != 0) {
                printf("[PW] mqtt connection lost; reconnecting\n");
                break;
            }
        }

        DisconnectBroker();
        osDelay(1000U);
    }
}

static void PurrwatchEntry(void)
{
    osThreadAttr_t attr;

    memset(&attr, 0, sizeof(attr));
    attr.name = "PurrwatchTask";
    attr.attr_bits = 0U;
    attr.cb_mem = NULL;
    attr.cb_size = 0U;
    attr.stack_mem = NULL;
    attr.stack_size = PW_TASK_STACK_SIZE;
    attr.priority = PW_TASK_PRIO;

    if (osThreadNew((osThreadFunc_t)PurrwatchTask, NULL, &attr) == NULL) {
        printf("[PW] failed to create PurrwatchTask\n");
    }
}

APP_FEATURE_INIT(PurrwatchEntry);
