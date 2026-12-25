/*
 * N5-C IA1 dedicated network task interface.
 *
 * Only compiled/enabled for the IA1 single-board build with N5_NET_ENABLE.
 * The sensor task submits finished N4 frames; the independent N5NetTask owns
 * Wi-Fi, DHCP, SNTP sampling, MQTT connect/heartbeat/reconnect and publishing.
 */
#ifndef N5_NET_H
#define N5_NET_H

#include <stdint.h>

#include "n4_board_config.h"
#include "sensor_frame.h"

/* Board-scoped node identity: IA1=env-01, IS1=pir-01, SF1=smoke-01. */
#define N5_NET_NODE_ID N4_BOARD_NODE_ID

typedef enum {
    N5_NET_OK = 0,
    N5_NET_FULL = 1,
    N5_NET_ERR_ARGUMENT = -1,
    N5_NET_ERR_STATE = -2
} n5_net_status_t;

/* Initialise ring/mutex and start N5NetTask once. Safe to call once at boot. */
n5_net_status_t n5_net_start(void);

/*
 * Copy one finished N4 frame into the bounded ring buffer.
 * Short critical section only; never blocks on Wi-Fi or MQTT.
 * Returns N5_NET_FULL when the ring is full (drop-newest policy).
 */
n5_net_status_t n5_net_submit_frame(const pw_sensor_frame_t *frame);

const char *n5_net_status_name(n5_net_status_t status);

#endif /* N5_NET_H */
