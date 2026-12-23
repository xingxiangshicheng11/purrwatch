/*
 * Small MQTT 3.1.1 client used by the PurrWatch node.
 *
 * The prebuilt iot_link mqtt_al layer on this WS63 SDK blocks for about one
 * second per publish, which makes 1 Hz telemetry and 5 Hz focus sampling
 * impossible. This client speaks MQTT 3.1.1 directly over lwIP sockets and
 * supports the subset needed by the node:
 *   - CONNECT with clean session and retained QoS1 Last Will (offline status)
 *   - SUBSCRIBE (QoS1) and inbound PUBLISH (QoS0/QoS1, sends PUBACK for QoS1)
 *   - outbound PUBLISH QoS0/QoS1 with retain flag
 *   - PINGREQ / PINGRESP keepalive and TCP disconnect detection
 *
 * The host argument is a dotted IPv4 literal (no DNS in this minimal client).
 */
#ifndef PW_MQTT_H
#define PW_MQTT_H

#include <stdint.h>

#define PW_MQTT_RX_BUF_LEN 512

typedef void (*pw_mqtt_msg_handler_t)(const char *topic, const uint8_t *payload, int payload_len);

typedef struct pw_mqtt {
    int fd;
    int connected;
    uint16_t next_packet_id;
    uint32_t keepalive_s;
    uint32_t last_tx_ms;
    uint32_t ping_sent_ms;
    int ping_outstanding;
    int connack_received;
    int connack_rc;
    int suback_received;
    int suback_rc;
    pw_mqtt_msg_handler_t handler;
    uint8_t rx_buf[PW_MQTT_RX_BUF_LEN];
} pw_mqtt_t;

/* Connect, send CONNECT and wait for a successful CONNACK. Returns 0 on success. */
int PwMqttConnect(pw_mqtt_t *m, const char *host, uint16_t port, const char *client_id,
                  const char *will_topic, const char *will_payload, uint32_t keepalive_s);

/* Subscribe to one topic filter and wait for SUBACK. Returns 0 when granted QoS <= requested. */
int PwMqttSubscribe(pw_mqtt_t *m, const char *topic_filter, int qos, pw_mqtt_msg_handler_t handler);

/* Publish a message. qos must be 0 or 1. Returns 0 when the packet was written to TCP. */
int PwMqttPublish(pw_mqtt_t *m, const char *topic, const char *payload, int payload_len,
                  int qos, int retain);

/* Service inbound packets and keepalive for up to wait_ms. Returns 0 while connected, -1 on loss. */
int PwMqttPoll(pw_mqtt_t *m, uint32_t wait_ms);

/* Send DISCONNECT (suppresses the will) and close the socket. */
void PwMqttDisconnect(pw_mqtt_t *m);

#endif /* PW_MQTT_H */
