#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>

#include "cmsis_os2.h"
#include "lwip/ip_addr.h"
#include "lwip/sockets.h"

#include "pw_mqtt.h"
#include "pw_net.h"

#define PW_MQTT_RX_BLOCK_MS 20U
#define PW_MQTT_PACKET_TIMEOUT_MS 2000U
#define PW_MQTT_CONNECT_TIMEOUT_MS 5000U
#define PW_MQTT_SUBACK_TIMEOUT_MS 5000U
#define PW_MQTT_PING_TIMEOUT_MS 5000U
#define PW_MQTT_SEND_TIMEOUT_MS 2000U

static uint16_t ReadU16(const uint8_t *p)
{
    return (uint16_t)(((uint16_t)p[0] << 8) | (uint16_t)p[1]);
}

static void WriteU16(uint8_t *p, uint16_t value)
{
    p[0] = (uint8_t)(value >> 8);
    p[1] = (uint8_t)(value & 0xFFU);
}

static int EncodeRemainingLength(uint8_t *out, int length)
{
    int count = 0;

    do {
        uint8_t byte = (uint8_t)(length % 128);
        length /= 128;
        if (length > 0) {
            byte |= 0x80U;
        }
        out[count++] = byte;
    } while (length > 0 && count < 4);
    return count;
}

static int AppendString(uint8_t *buf, int pos, int cap, const char *value)
{
    int len = (int)strlen(value);

    if (len > 65535 || pos + 2 + len > cap) {
        return -1;
    }
    WriteU16(&buf[pos], (uint16_t)len);
    memcpy(&buf[pos + 2], value, (size_t)len);
    return pos + 2 + len;
}

static int SendAll(pw_mqtt_t *m, const uint8_t *data, int len)
{
    int off = 0;
    uint32_t start = PwUptimeMs();

    while (off < len) {
        int rc = (int)send(m->fd, data + off, (size_t)(len - off), 0);
        if (rc > 0) {
            off += rc;
            continue;
        }
        if (rc < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) {
            if ((uint32_t)(PwUptimeMs() - start) < PW_MQTT_SEND_TIMEOUT_MS) {
                (void)osDelay(1U);
                continue;
            }
        }
        return -1;
    }
    m->last_tx_ms = PwUptimeMs();
    return 0;
}

/* Reads exactly len bytes; returns 0 on success, -1 on timeout/close/error. */
static int RecvExact(pw_mqtt_t *m, uint8_t *buf, int len, uint32_t deadline)
{
    int got = 0;

    while (got < len) {
        int rc = (int)recv(m->fd, buf + got, (size_t)(len - got), 0);
        if (rc > 0) {
            got += rc;
            continue;
        }
        if (rc == 0) {
            return -1;
        }
        if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
            if ((int32_t)(PwUptimeMs() - deadline) >= 0) {
                return -1;
            }
            continue;
        }
        return -1;
    }
    return 0;
}

static uint16_t NextPacketId(pw_mqtt_t *m)
{
    m->next_packet_id++;
    if (m->next_packet_id == 0U) {
        m->next_packet_id = 1U;
    }
    return m->next_packet_id;
}

static int SendPacket(pw_mqtt_t *m, uint8_t fixed_header, const uint8_t *body, int body_len)
{
    uint8_t packet[768];
    int pos = 0;

    if (body_len < 0 || body_len > (int)sizeof(packet) - 5) {
        return -1;
    }
    packet[pos++] = fixed_header;
    pos += EncodeRemainingLength(&packet[pos], body_len);
    if (body_len > 0) {
        memcpy(&packet[pos], body, (size_t)body_len);
        pos += body_len;
    }
    return SendAll(m, packet, pos);
}

/* Returns 1 when one complete packet was processed, 0 when no packet was ready, -1 on failure. */
static int ReadPacket(pw_mqtt_t *m)
{
    uint8_t header;
    uint32_t deadline;
    int multiplier = 1;
    int remaining = 0;
    int i;
    int rc;

    rc = (int)recv(m->fd, &header, 1, 0);
    if (rc == 0) {
        return -1;
    }
    if (rc < 0) {
        if (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR) {
            return 0;
        }
        return -1;
    }

    deadline = PwUptimeMs() + PW_MQTT_PACKET_TIMEOUT_MS;
    for (i = 0; i < 4; i++) {
        uint8_t byte = 0;
        if (RecvExact(m, &byte, 1, deadline) != 0) {
            return -1;
        }
        remaining += (int)(byte & 0x7FU) * multiplier;
        multiplier *= 128;
        if ((byte & 0x80U) == 0U) {
            break;
        }
        if (i == 3) {
            return -1;
        }
    }
    if (remaining < 0 || remaining >= (int)sizeof(m->rx_buf)) {
        return -1;
    }
    if (remaining > 0 && RecvExact(m, m->rx_buf, remaining, deadline) != 0) {
        return -1;
    }

    {
        int type = (int)(header >> 4);
        int flags = (int)(header & 0x0FU);

        if (type == 2) { /* CONNACK */
            if (remaining >= 2) {
                m->connack_rc = (int)m->rx_buf[1];
                m->connack_received = 1;
            }
        } else if (type == 3) { /* PUBLISH from broker */
            int qos = (flags >> 1) & 0x03;
            int pos = 0;
            int tlen;
            char topic[96];
            int copy_len;
            uint16_t packet_id = 0;

            if (remaining < 2) {
                return -1;
            }
            tlen = (int)ReadU16(m->rx_buf);
            pos = 2;
            if (tlen < 0 || pos + tlen > remaining) {
                return -1;
            }
            copy_len = (tlen < (int)sizeof(topic) - 1) ? tlen : (int)sizeof(topic) - 1;
            memcpy(topic, &m->rx_buf[pos], (size_t)copy_len);
            topic[copy_len] = '\0';
            pos += tlen;
            if (qos > 0) {
                if (pos + 2 > remaining) {
                    return -1;
                }
                packet_id = ReadU16(&m->rx_buf[pos]);
                pos += 2;
            }
            if (qos == 1) {
                uint8_t ack[4];
                ack[0] = 0x40; /* PUBACK */
                ack[1] = 0x02;
                WriteU16(&ack[2], packet_id);
                (void)SendAll(m, ack, 4);
            } else if (qos == 2) {
                return -1; /* this node only subscribes with QoS1 */
            }
            if (m->handler != NULL) {
                m->handler(topic, &m->rx_buf[pos], remaining - pos);
            }
        } else if (type == 4) {
            /* PUBACK: outbound QoS1 status is fire-and-forget from the caller's point of view. */
        } else if (type == 9) { /* SUBACK */
            if (remaining >= 3) {
                m->suback_rc = (int)m->rx_buf[remaining - 1];
                m->suback_received = 1;
            }
        } else if (type == 13) { /* PINGRESP */
            m->ping_outstanding = 0;
        }
        /* Other packet types are ignored. */
    }
    return 1;
}

static int CheckKeepalive(pw_mqtt_t *m)
{
    uint32_t now = PwUptimeMs();

    if (m->ping_outstanding) {
        if ((uint32_t)(now - m->ping_sent_ms) >= PW_MQTT_PING_TIMEOUT_MS) {
            return -1;
        }
        return 0;
    }
    if (m->keepalive_s > 0U && (uint32_t)(now - m->last_tx_ms) >= m->keepalive_s * 500U) {
        uint8_t ping[2];
        ping[0] = 0xC0;
        ping[1] = 0x00;
        if (SendAll(m, ping, 2) != 0) {
            return -1;
        }
        m->ping_outstanding = 1;
        m->ping_sent_ms = now;
    }
    return 0;
}

int PwMqttPoll(pw_mqtt_t *m, uint32_t wait_ms)
{
    uint32_t start = PwUptimeMs();

    if (m == NULL || m->fd < 0) {
        return -1;
    }
    for (;;) {
        int rc;

        if (m->connected && CheckKeepalive(m) != 0) {
            return -1;
        }
        rc = ReadPacket(m);
        if (rc < 0) {
            return -1;
        }
        if (rc > 0) {
            return 0;
        }
        if ((uint32_t)(PwUptimeMs() - start) >= wait_ms) {
            return 0;
        }
    }
}

static int OpenSocket(pw_mqtt_t *m, const char *host, uint16_t port)
{
    ip4_addr_t ip;
    struct sockaddr_in address;
    struct timeval rx_timeout;
    struct timeval tx_timeout;
    int fd;

    if (!ip4addr_aton(host, &ip)) {
        printf("[PWMQTT] invalid broker IPv4 \"%s\"\n", host);
        return -1;
    }
    fd = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (fd < 0) {
        printf("[PWMQTT] socket() failed\n");
        return -1;
    }
    rx_timeout.tv_sec = 0;
    rx_timeout.tv_usec = (long)(PW_MQTT_RX_BLOCK_MS * 1000U);
    (void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &rx_timeout, sizeof(rx_timeout));
    tx_timeout.tv_sec = 2;
    tx_timeout.tv_usec = 0;
    (void)setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tx_timeout, sizeof(tx_timeout));

    memset(&address, 0, sizeof(address));
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = ip.addr;
    if (connect(fd, (struct sockaddr *)&address, sizeof(address)) != 0) {
        printf("[PWMQTT] TCP connect to %s:%u failed (errno=%d)\n", host, (unsigned int)port, errno);
        lwip_close(fd);
        return -1;
    }
    m->fd = fd;
    return 0;
}

int PwMqttConnect(pw_mqtt_t *m, const char *host, uint16_t port, const char *client_id,
                  const char *will_topic, const char *will_payload, uint32_t keepalive_s)
{
    uint8_t body[512];
    int pos = 0;
    uint8_t flags;
    uint32_t deadline;

    if (m == NULL) {
        return -1;
    }
    memset(m, 0, sizeof(*m));
    m->fd = -1;
    m->keepalive_s = keepalive_s;

    if (OpenSocket(m, host, port) != 0) {
        return -1;
    }

    /* Variable header: protocol name, level 4 (MQTT 3.1.1), flags, keepalive. */
    body[pos++] = 0x00;
    body[pos++] = 0x04;
    body[pos++] = 'M';
    body[pos++] = 'Q';
    body[pos++] = 'T';
    body[pos++] = 'T';
    body[pos++] = 0x04;
    flags = 0x02U; /* clean session */
    if (will_topic != NULL && will_payload != NULL) {
        flags |= 0x04U | 0x08U | 0x20U; /* will flag, will QoS1, will retain */
    }
    body[pos++] = flags;
    WriteU16(&body[pos], (uint16_t)keepalive_s);
    pos += 2;

    pos = AppendString(body, pos, (int)sizeof(body), client_id);
    if (pos < 0) {
        lwip_close(m->fd);
        m->fd = -1;
        return -1;
    }
    if (will_topic != NULL && will_payload != NULL) {
        pos = AppendString(body, pos, (int)sizeof(body), will_topic);
        if (pos >= 0) {
            pos = AppendString(body, pos, (int)sizeof(body), will_payload);
        }
        if (pos < 0) {
            lwip_close(m->fd);
            m->fd = -1;
            return -1;
        }
    }
    if (SendPacket(m, 0x10, body, pos) != 0) {
        printf("[PWMQTT] CONNECT send failed\n");
        lwip_close(m->fd);
        m->fd = -1;
        return -1;
    }

    deadline = PwUptimeMs() + PW_MQTT_CONNECT_TIMEOUT_MS;
    while (!m->connack_received) {
        if (PwMqttPoll(m, 50U) != 0) {
            printf("[PWMQTT] connection closed while waiting for CONNACK\n");
            lwip_close(m->fd);
            m->fd = -1;
            return -1;
        }
        if ((int32_t)(PwUptimeMs() - deadline) >= 0) {
            printf("[PWMQTT] CONNACK timeout\n");
            lwip_close(m->fd);
            m->fd = -1;
            return -1;
        }
    }
    if (m->connack_rc != 0) {
        printf("[PWMQTT] CONNACK rejected rc=%d\n", m->connack_rc);
        lwip_close(m->fd);
        m->fd = -1;
        return -1;
    }
    m->connected = 1;
    m->last_tx_ms = PwUptimeMs();
    return 0;
}

int PwMqttSubscribe(pw_mqtt_t *m, const char *topic_filter, int qos, pw_mqtt_msg_handler_t handler)
{
    uint8_t body[256];
    uint16_t packet_id;
    int pos = 0;
    uint32_t deadline;

    if (m == NULL || !m->connected) {
        return -1;
    }
    packet_id = NextPacketId(m);
    WriteU16(&body[pos], packet_id);
    pos += 2;
    pos = AppendString(body, pos, (int)sizeof(body), topic_filter);
    if (pos < 0 || pos + 1 > (int)sizeof(body)) {
        return -1;
    }
    body[pos++] = (uint8_t)((qos < 0) ? 0 : (qos > 2 ? 2 : qos));

    m->handler = handler;
    m->suback_received = 0;
    m->suback_rc = 0x80;
    if (SendPacket(m, 0x82, body, pos) != 0) {
        printf("[PWMQTT] SUBSCRIBE send failed\n");
        return -1;
    }

    deadline = PwUptimeMs() + PW_MQTT_SUBACK_TIMEOUT_MS;
    while (!m->suback_received) {
        if (PwMqttPoll(m, 50U) != 0) {
            printf("[PWMQTT] connection closed while waiting for SUBACK\n");
            return -1;
        }
        if ((int32_t)(PwUptimeMs() - deadline) >= 0) {
            printf("[PWMQTT] SUBACK timeout\n");
            return -1;
        }
    }
    if (m->suback_rc > qos) {
        printf("[PWMQTT] SUBACK returned 0x%02X for requested QoS %d\n", m->suback_rc, qos);
        return -1;
    }
    return 0;
}

int PwMqttPublish(pw_mqtt_t *m, const char *topic, const char *payload, int payload_len,
                  int qos, int retain)
{
    uint8_t body[512];
    uint8_t header;
    int pos = 0;
    int tlen;

    if (m == NULL || !m->connected) {
        return -1;
    }
    if (payload_len < 0 || qos < 0 || qos > 1) {
        return -1;
    }
    tlen = (int)strlen(topic);
    if (tlen <= 0 || 2 + tlen + payload_len + (qos > 0 ? 2 : 0) > (int)sizeof(body)) {
        return -1;
    }
    WriteU16(&body[pos], (uint16_t)tlen);
    pos += 2;
    memcpy(&body[pos], topic, (size_t)tlen);
    pos += tlen;
    if (qos > 0) {
        WriteU16(&body[pos], NextPacketId(m));
        pos += 2;
    }
    memcpy(&body[pos], payload, (size_t)payload_len);
    pos += payload_len;

    header = (uint8_t)(0x30 | (qos << 1) | (retain ? 1 : 0));
    return SendPacket(m, header, body, pos);
}

void PwMqttDisconnect(pw_mqtt_t *m)
{
    if (m == NULL) {
        return;
    }
    if (m->fd >= 0) {
        if (m->connected) {
            static const uint8_t disconnect_packet[2] = { 0xE0, 0x00 };
            (void)SendAll(m, disconnect_packet, 2);
        }
        lwip_close(m->fd);
    }
    m->fd = -1;
    m->connected = 0;
    m->handler = NULL;
}
