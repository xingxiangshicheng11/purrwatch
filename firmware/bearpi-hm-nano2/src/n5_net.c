/*
 * N5-C IA1 network task: Wi-Fi STA + DHCP + SNTP + MQTT over the historical
 * pw_net.c/pw_mqtt.c implementation, fed by the N4 unified frame through the
 * N5-B payload and ring modules.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "cmsis_os2.h"

#include "wifi_device.h"

#include "n5_identity.h"
#include "n5_net.h"
#include "n5_payload.h"
#include "n5_policy.h"
#include "n5_ring.h"
#include "pw_mqtt.h"
#include "pw_net.h"
#include "purrwatch_config.h"

#define N5_TOPIC_LEN 128U
#define N5_PAYLOAD_BUF_LEN N5_PAYLOAD_RECOMMENDED_JSON_LEN
#define N5_WILL_BUF_LEN 192U
#define N5_STATUS_BUF_LEN 160U
#define N5_NET_TASK_STACK_SIZE (1024U * 16U)
#define N5_NET_TASK_PRIO osPriorityNormal
#define N5_MQTT_POLL_MS 20U
#define N5_WIFI_CHECK_INTERVAL_MS 5000U

#ifndef PURRWATCH_MQTT_KEEPALIVE_S
#define PURRWATCH_MQTT_KEEPALIVE_S 30U
#endif
#ifndef PURRWATCH_STATUS_INTERVAL_MS
#define PURRWATCH_STATUS_INTERVAL_MS 10000U
#endif
#ifndef PURRWATCH_NTP_TIMEOUT_MS
#define PURRWATCH_NTP_TIMEOUT_MS 1500U
#endif
#ifndef PURRWATCH_TIME_RETRY_MS
#define PURRWATCH_TIME_RETRY_MS 60000U
#endif
#ifdef PURRWATCH_NTP_SERVER_IP
#define N5_NTP_SERVER1 PURRWATCH_NTP_SERVER_IP
#else
#define N5_NTP_SERVER1 NULL
#endif
#ifdef PURRWATCH_NTP_SERVER_IP2
#define N5_NTP_SERVER2 PURRWATCH_NTP_SERVER_IP2
#else
#define N5_NTP_SERVER2 NULL
#endif

typedef enum {
    N5_STATE_WIFI_CONNECTING = 0,
    N5_STATE_MQTT_CONNECTING,
    N5_STATE_ONLINE
} n5_state_t;

static n5_ring_t g_ring;
static osMutexId_t g_ring_mutex = NULL;
static int g_net_started = 0;

static char g_topic_telemetry[N5_TOPIC_LEN];
static char g_topic_status[N5_TOPIC_LEN];
static char g_client_id[96];
static char g_will_buf[N5_WILL_BUF_LEN];
static pw_mqtt_t g_mqtt;

static const char *N5StateName(n5_state_t state)
{
    switch (state) {
        case N5_STATE_WIFI_CONNECTING:
            return "WIFI_CONNECTING";
        case N5_STATE_MQTT_CONNECTING:
            return "MQTT_CONNECTING";
        case N5_STATE_ONLINE:
            return "ONLINE";
        default:
            return "UNKNOWN";
    }
}

static void N5DelayMs(uint32_t ms)
{
    uint32_t freq = osKernelGetTickFreq();
    uint32_t ticks;

    if (freq == 0U) {
        freq = 100U;
    }
    ticks = (uint32_t)(((uint64_t)ms * (uint64_t)freq + 999ULL) / 1000ULL);
    if (ticks == 0U) {
        ticks = 1U;
    }
    (void)osDelay(ticks);
}

static int RingPop(pw_sensor_frame_t *frame)
{
    n5_ring_status_t ring_status;

    if (frame == NULL || g_ring_mutex == NULL) {
        return 0;
    }
    if (osMutexAcquire(g_ring_mutex, osWaitForever) != osOK) {
        return 0;
    }
    ring_status = n5_ring_pop(&g_ring, frame);
    (void)osMutexRelease(g_ring_mutex);
    return (ring_status == N5_RING_OK) ? 1 : 0;
}

static void RingStats(uint32_t *count, uint32_t *dropped)
{
    *count = 0U;
    *dropped = 0U;
    if (g_ring_mutex == NULL) {
        return;
    }
    if (osMutexAcquire(g_ring_mutex, osWaitForever) == osOK) {
        *count = n5_ring_count(&g_ring);
        *dropped = n5_ring_dropped(&g_ring);
        (void)osMutexRelease(g_ring_mutex);
    }
}

static void BuildClientId(void)
{
    unsigned char mac[6];

    memset(mac, 0, sizeof(mac));
    if (GetDeviceMacAddress(mac) == WIFI_SUCCESS &&
        n5_identity_build_client_id(N5_NET_NODE_ID, mac, g_client_id, sizeof(g_client_id)) ==
            N5_IDENTITY_OK) {
        return;
    }
    if (n5_identity_build_fallback_client_id(N5_NET_NODE_ID, g_client_id, sizeof(g_client_id)) !=
        N5_IDENTITY_OK) {
        g_client_id[0] = '\0';
        printf("[N5] client id build failed\n");
        return;
    }
    printf("[N5] wifi mac unavailable; using fallback client id\n");
}

static int BuildStatusJson(char *buf, size_t buf_len, int online)
{
    int written;

    if (PwTimeIsSynced()) {
        written = snprintf(buf, buf_len, "{\"node_id\":\"%s\",\"ts_ms\":%llu,\"online\":%s}",
                           N5_NET_NODE_ID,
                           (unsigned long long)PwEpochMs(),
                           online ? "true" : "false");
    } else {
        written = snprintf(buf, buf_len, "{\"node_id\":\"%s\",\"online\":%s}",
                           N5_NET_NODE_ID,
                           online ? "true" : "false");
    }
    if (written <= 0 || (size_t)written >= buf_len) {
        return -1;
    }
    return written;
}

static int PublishStatus(int online)
{
    char payload[N5_STATUS_BUF_LEN];
    int len = BuildStatusJson(payload, sizeof(payload), online);
    int rc;

    if (len < 0) {
        printf("[N5] status json too long\n");
        return -1;
    }
    rc = PwMqttPublish(&g_mqtt, g_topic_status, payload, len, 1, 1);
    if (rc != 0) {
        printf("[N5] status publish failed online=%d\n", online);
        return -1;
    }
    printf("[N5] status online=%s len=%d\n", online ? "true" : "false", len);
    return 0;
}

static int ConnectBroker(void)
{
    int will_len;
    int rc;

    if (g_client_id[0] == '\0') {
        BuildClientId();
    }
    will_len = BuildStatusJson(g_will_buf, sizeof(g_will_buf), 0);
    if (will_len < 0) {
        printf("[N5] will json too long\n");
        return -1;
    }

    rc = PwMqttConnect(&g_mqtt, PURRWATCH_MQTT_HOST, (uint16_t)PURRWATCH_MQTT_PORT,
                       g_client_id, g_topic_status, g_will_buf,
                       (uint32_t)PURRWATCH_MQTT_KEEPALIVE_S);
    if (rc != 0) {
        printf("[N5] mqtt connect failed broker=%s:%u\n",
               PURRWATCH_MQTT_HOST, (unsigned int)PURRWATCH_MQTT_PORT);
        return -1;
    }
    if (PublishStatus(1) != 0) {
        printf("[N5] mqtt online status publish failed\n");
        PwMqttDisconnect(&g_mqtt);
        return -1;
    }
    printf("[N5] mqtt connected broker=%s:%u client=%s\n",
           PURRWATCH_MQTT_HOST, (unsigned int)PURRWATCH_MQTT_PORT, g_client_id);
    return 0;
}

static int PublishTelemetry(const pw_sensor_frame_t *queued)
{
    pw_sensor_frame_t frame = *queued;
    char payload[N5_PAYLOAD_BUF_LEN];
    size_t len = 0U;
    n5_payload_status_t payload_status;
    uint32_t qlen = 0U;
    uint32_t drops = 0U;

    if (PwTimeIsSynced()) {
        (void)pw_sensor_frame_set_time(&frame, PwEpochMs(), 1U);
    }

    payload_status = n5_payload_build_json(&frame, N5_NET_NODE_ID, "normal",
                                           payload, sizeof(payload), &len);
    if (payload_status != N5_PAYLOAD_OK) {
        printf("[N5] payload build failed status=%s; frame dropped seq=%lu\n",
               n5_payload_status_name(payload_status), (unsigned long)frame.seq);
        return 0;
    }

    if (PwMqttPublish(&g_mqtt, g_topic_telemetry, payload, (int)len, 0, 0) != 0) {
        printf("[N5] telemetry publish failed seq=%lu\n", (unsigned long)frame.seq);
        return -1;
    }

    RingStats(&qlen, &drops);
    printf("[N5] tx seq=%lu len=%u qlen=%lu drops=%lu payload=%s\n",
           (unsigned long)frame.seq, (unsigned int)len,
           (unsigned long)qlen, (unsigned long)drops, payload);
    return 0;
}

static void N5NetTask(void *argument)
{
    n5_state_t state = N5_STATE_WIFI_CONNECTING;
    n5_state_t last_state = (n5_state_t)99;
    uint32_t backoff_ms = N5_NET_BACKOFF_MIN_MS;
    uint32_t next_status_ms = 0U;
    uint32_t next_wifi_check_ms = 0U;
    pw_sensor_frame_t frame;

    (void)argument;
    printf("[N5] task boot node=%s broker=%s:%u keepalive=%us status=%ums\n",
           N5_NET_NODE_ID, PURRWATCH_MQTT_HOST, (unsigned int)PURRWATCH_MQTT_PORT,
           (unsigned int)PURRWATCH_MQTT_KEEPALIVE_S,
           (unsigned int)PURRWATCH_STATUS_INTERVAL_MS);
    PwTimeStart(N5_NTP_SERVER1, N5_NTP_SERVER2,
                (uint32_t)PURRWATCH_NTP_TIMEOUT_MS, (uint32_t)PURRWATCH_TIME_RETRY_MS);

    for (;;) {
        uint32_t now;
        uint32_t qlen = 0U;
        uint32_t drops = 0U;

        if (state != last_state) {
            printf("[N5] state=%s\n", N5StateName(state));
            last_state = state;
        }
        now = PwUptimeMs();

        if (state == N5_STATE_WIFI_CONNECTING) {
            if (PwNetEnsureWifi(PURRWATCH_WIFI_SSID, PURRWATCH_WIFI_PASSWORD) == 0) {
                if (g_client_id[0] == '\0') {
                    BuildClientId();
                }
                RingStats(&qlen, &drops);
                printf("[N5] wifi connected client_id=%s qlen=%lu drops=%lu\n",
                       g_client_id, (unsigned long)qlen, (unsigned long)drops);
                state = N5_STATE_MQTT_CONNECTING;
                backoff_ms = N5_NET_BACKOFF_MIN_MS;
                continue;
            }
            RingStats(&qlen, &drops);
            printf("[N5] wifi connect failed; retry in %lu ms qlen=%lu drops=%lu\n",
                   (unsigned long)backoff_ms, (unsigned long)qlen, (unsigned long)drops);
            N5DelayMs(backoff_ms);
            backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
            continue;
        }

        if (state == N5_STATE_MQTT_CONNECTING) {
            if (PwNetEnsureWifi(PURRWATCH_WIFI_SSID, PURRWATCH_WIFI_PASSWORD) != 0) {
                printf("[N5] wifi lost before mqtt connect; retry in %lu ms\n",
                       (unsigned long)backoff_ms);
                state = N5_STATE_WIFI_CONNECTING;
                N5DelayMs(backoff_ms);
                backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
                continue;
            }
            PwTimePoll();
            if (ConnectBroker() == 0) {
                now = PwUptimeMs();
                next_status_ms = now + PURRWATCH_STATUS_INTERVAL_MS;
                next_wifi_check_ms = now + N5_WIFI_CHECK_INTERVAL_MS;
                state = N5_STATE_ONLINE;
                backoff_ms = N5_NET_BACKOFF_MIN_MS;
                continue;
            }
            printf("[N5] mqtt connect failed; retry in %lu ms\n", (unsigned long)backoff_ms);
            N5DelayMs(backoff_ms);
            backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
            continue;
        }

        /* N5_STATE_ONLINE: service time, Wi-Fi health, MQTT, heartbeat, ring. */
        now = PwUptimeMs();
        PwTimePoll();

        if (n5_policy_time_reached(now, next_wifi_check_ms)) {
            next_wifi_check_ms = now + N5_WIFI_CHECK_INTERVAL_MS;
            if (PwNetEnsureWifi(PURRWATCH_WIFI_SSID, PURRWATCH_WIFI_PASSWORD) != 0) {
                RingStats(&qlen, &drops);
                printf("[N5] wifi link lost; reconnect in %lu ms qlen=%lu drops=%lu\n",
                       (unsigned long)backoff_ms, (unsigned long)qlen, (unsigned long)drops);
                PwMqttDisconnect(&g_mqtt);
                state = N5_STATE_WIFI_CONNECTING;
                N5DelayMs(backoff_ms);
                backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
                continue;
            }
        }

        now = PwUptimeMs();
        if (n5_policy_time_reached(now, next_status_ms)) {
            if (PublishStatus(1) != 0) {
                printf("[N5] heartbeat failed; reconnect in %lu ms\n", (unsigned long)backoff_ms);
                PwMqttDisconnect(&g_mqtt);
                state = N5_STATE_MQTT_CONNECTING;
                N5DelayMs(backoff_ms);
                backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
                continue;
            }
            next_status_ms = now + PURRWATCH_STATUS_INTERVAL_MS;
        }

        if (RingPop(&frame)) {
            if (PublishTelemetry(&frame) != 0) {
                printf("[N5] telemetry publish lost; reconnect in %lu ms\n",
                       (unsigned long)backoff_ms);
                PwMqttDisconnect(&g_mqtt);
                state = N5_STATE_MQTT_CONNECTING;
                N5DelayMs(backoff_ms);
                backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
                continue;
            }
        }

        if (PwMqttPoll(&g_mqtt, N5_MQTT_POLL_MS) != 0) {
            RingStats(&qlen, &drops);
            printf("[N5] mqtt connection lost; reconnect in %lu ms qlen=%lu drops=%lu\n",
                   (unsigned long)backoff_ms, (unsigned long)qlen, (unsigned long)drops);
            PwMqttDisconnect(&g_mqtt);
            state = N5_STATE_MQTT_CONNECTING;
            N5DelayMs(backoff_ms);
            backoff_ms = n5_policy_next_backoff_ms(backoff_ms);
        }
    }
}

n5_net_status_t n5_net_start(void)
{
    osThreadAttr_t attr;

    if (g_net_started) {
        return N5_NET_OK;
    }
    if (n5_ring_init(&g_ring) != N5_RING_OK) {
        return N5_NET_ERR_STATE;
    }
    if (g_ring_mutex == NULL) {
        g_ring_mutex = osMutexNew(NULL);
        if (g_ring_mutex == NULL) {
            printf("[N5] ring mutex create failed\n");
            return N5_NET_ERR_STATE;
        }
    }

    memset(&g_mqtt, 0, sizeof(g_mqtt));
    g_mqtt.fd = -1;
    if (n5_identity_build_telemetry_topic(N5_NET_NODE_ID, g_topic_telemetry,
                                          sizeof(g_topic_telemetry)) != N5_IDENTITY_OK ||
        n5_identity_build_status_topic(N5_NET_NODE_ID, g_topic_status,
                                       sizeof(g_topic_status)) != N5_IDENTITY_OK) {
        printf("[N5] topic build failed for node=%s\n", N5_NET_NODE_ID);
        return N5_NET_ERR_STATE;
    }

    memset(&attr, 0, sizeof(attr));
    attr.name = "N5NetTask";
    attr.attr_bits = 0U;
    attr.cb_mem = NULL;
    attr.cb_size = 0U;
    attr.stack_mem = NULL;
    attr.stack_size = N5_NET_TASK_STACK_SIZE;
    attr.priority = N5_NET_TASK_PRIO;
    if (osThreadNew((osThreadFunc_t)N5NetTask, NULL, &attr) == NULL) {
        printf("[N5] failed to create N5NetTask\n");
        return N5_NET_ERR_STATE;
    }
    g_net_started = 1;
    printf("[N5] task started node=%s\n", N5_NET_NODE_ID);
    return N5_NET_OK;
}

n5_net_status_t n5_net_submit_frame(const pw_sensor_frame_t *frame)
{
    n5_ring_status_t ring_status;

    if (frame == NULL) {
        return N5_NET_ERR_ARGUMENT;
    }
    if (!g_net_started || g_ring_mutex == NULL) {
        return N5_NET_ERR_STATE;
    }
    if (osMutexAcquire(g_ring_mutex, osWaitForever) != osOK) {
        return N5_NET_ERR_STATE;
    }
    ring_status = n5_ring_push(&g_ring, frame);
    (void)osMutexRelease(g_ring_mutex);
    if (ring_status == N5_RING_OK) {
        return N5_NET_OK;
    }
    if (ring_status == N5_RING_FULL) {
        return N5_NET_FULL;
    }
    return N5_NET_ERR_STATE;
}

const char *n5_net_status_name(n5_net_status_t status)
{
    switch (status) {
        case N5_NET_OK:
            return "OK";
        case N5_NET_FULL:
            return "FULL";
        case N5_NET_ERR_ARGUMENT:
            return "ARGUMENT";
        case N5_NET_ERR_STATE:
            return "STATE";
        default:
            return "UNKNOWN";
    }
}
