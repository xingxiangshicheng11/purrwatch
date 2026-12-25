/*
 * N5-B board-agnostic MQTT telemetry payload mapping for BearPi-HM Nano 2.
 *
 * Converts an N4 unified sensor frame into the flat JSON payload expected by
 * the PurrWatch backend. This module has no Wi-Fi/MQTT/SNTP dependency and
 * does not include any N4_BOARD_* board-selection macro: it maps whichever
 * fields are marked valid=1 with source=HARDWARE, so the same code works for
 * IA1, IS1, SF1 and ALL profiles.
 *
 * Safety rules:
 *   - PIR motion means human/heat activity only, never cat presence.
 *   - MQ-2 is emitted only as raw ADC millivolts (smoke_mv); no PPM value and
 *     no smoke_alarm field are ever emitted.
 *   - FOOD/WATER are currently SIMULATED and are always serialized as
 *     "food_g":null / "water_g":null. They are never emitted as real weights.
 *   - When time_valid is 0 (or ts_ms is invalid/0), ts_ms is omitted instead
 *     of fabricating a Unix timestamp from the boot clock.
 */
#ifndef N5_PAYLOAD_H
#define N5_PAYLOAD_H

#include <stddef.h>
#include <stdint.h>

#include "sensor_frame.h"

#define N5_PAYLOAD_NODE_ID_MAX 64U
#define N5_PAYLOAD_SAMPLING_MODE_MAX 16U
#define N5_PAYLOAD_RECOMMENDED_JSON_LEN 384U

typedef enum {
    N5_PAYLOAD_OK = 0,
    N5_PAYLOAD_ERR_ARGUMENT = -1,
    N5_PAYLOAD_ERR_RANGE = -2,
    N5_PAYLOAD_ERR_BUFFER = -3
} n5_payload_status_t;

/*
 * Flat transport view of one N4 sensor frame.
 *
 * has_* flags are 1 only when the corresponding field is present and allowed
 * to be sent. node_id and sampling_mode are bounded, NUL-terminated copies;
 * no pointers into caller memory are stored.
 */
typedef struct {
    char node_id[N5_PAYLOAD_NODE_ID_MAX + 1U];
    char sampling_mode[N5_PAYLOAD_SAMPLING_MODE_MAX];

    uint8_t has_ts_ms;
    uint64_t ts_ms;

    uint8_t has_temp_c;
    float temp_c;

    uint8_t has_humidity_pct;
    float humidity_pct;

    uint8_t has_light_lux;
    float light_lux;

    uint8_t has_pir_motion;
    uint8_t pir_motion; /* 1 = human/heat motion, 0 = idle; never cat presence */

    uint8_t has_mq2_adc_mv;
    uint32_t mq2_adc_mv; /* raw ADC millivolts; never PPM or an alarm conclusion */
} n5_payload_t;

/*
 * Map frame to payload.
 *
 * node_id must match ^[A-Za-z0-9_-]+$ and be 1..64 characters (the backend
 * SensorNode constraint). sampling_mode may be "normal" or "focus"; NULL uses
 * "normal". All other arguments are required. The output is fully reset
 * before mapping; on failure it is left empty (zeroed).
 */
n5_payload_status_t n5_payload_from_frame(const pw_sensor_frame_t *frame,
                                          const char *node_id,
                                          const char *sampling_mode,
                                          n5_payload_t *out);

/*
 * Serialize payload as compact flat JSON.
 *
 * The buffer must have room for the JSON bytes plus a trailing NUL. On success
 * *out_len (when non-NULL) is the number of bytes written excluding NUL. On
 * N5_PAYLOAD_ERR_BUFFER the buffer is cleared to an empty string and
 * *out_len (when non-NULL) receives the required JSON byte count excluding
 * NUL, so the caller can allocate out_len + 1. On other errors the buffer is
 * cleared to an empty string. Output never contains smoke_alarm, PPM fields,
 * beep fields, seq, uptime_ms or non-null FOOD/WATER values.
 */
n5_payload_status_t n5_payload_to_json(const n5_payload_t *payload,
                                       char *buf, size_t buf_len,
                                       size_t *out_len);

/* Convenience wrapper: from_frame() followed by to_json(). */
n5_payload_status_t n5_payload_build_json(const pw_sensor_frame_t *frame,
                                          const char *node_id,
                                          const char *sampling_mode,
                                          char *buf, size_t buf_len,
                                          size_t *out_len);

const char *n5_payload_status_name(n5_payload_status_t status);

#endif /* N5_PAYLOAD_H */
