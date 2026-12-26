/*
 * N5-D board-scoped MQTT identity helpers for BearPi-HM Nano 2.
 *
 * Pure C helpers shared by IA1, IS1 and SF1 firmware: build contract topics
 * and unique client IDs from the board node ID and Wi-Fi MAC address.
 * No SDK, Wi-Fi or MQTT dependency so host tests can verify isolation.
 */
#ifndef N5_IDENTITY_H
#define N5_IDENTITY_H

#include <stddef.h>

#define N5_IDENTITY_NODE_ID_MAX 64U

typedef enum {
    N5_IDENTITY_OK = 0,
    N5_IDENTITY_ERR_ARGUMENT = -1,
    N5_IDENTITY_ERR_BUFFER = -2
} n5_identity_status_t;

n5_identity_status_t n5_identity_build_telemetry_topic(const char *node_id,
                                                       char *buf, size_t buf_len);

n5_identity_status_t n5_identity_build_status_topic(const char *node_id,
                                                    char *buf, size_t buf_len);

/*
 * Client ID: "purrwatch-<node_id>-<12 lowercase hex MAC digits>".
 * mac must point to 6 bytes. Returns ERR_BUFFER if the output does not fit.
 */
n5_identity_status_t n5_identity_build_client_id(const char *node_id,
                                                 const unsigned char mac[6],
                                                 char *buf, size_t buf_len);

/* Deterministic fallback used only when GetDeviceMacAddress() is unavailable. */
n5_identity_status_t n5_identity_build_fallback_client_id(const char *node_id,
                                                          char *buf, size_t buf_len);

const char *n5_identity_status_name(n5_identity_status_t status);

#endif /* N5_IDENTITY_H */
