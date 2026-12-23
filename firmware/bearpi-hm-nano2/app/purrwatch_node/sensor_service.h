/*
 * Lab 02: SHT30 measurement service (platform independent)
 *
 * One measurement transaction:
 *   write command 0x24 0x00 -> wait conversion -> read 6 bytes -> decode
 * The I2C transfer is injected through sensor_transport_t, and the waiting
 * function through sensor_delay_ms_fn, so the complete service can be tested
 * on a host with a fake transport (fault injection) and reused unchanged on
 * the board.
 */
#ifndef SENSOR_SERVICE_H
#define SENSOR_SERVICE_H

#include <stddef.h>
#include <stdint.h>

#include "sht3x_codec.h"

/* SHT3x single shot, high repeatability, clock stretching disabled. */
#define SHT3X_CMD_SINGLE_SHOT_MSB 0x24U
#define SHT3X_CMD_SINGLE_SHOT_LSB 0x00U

/* Datasheet maximum conversion time is 15 ms (2.4-5.5 V); 20 ms adds margin. */
#define SHT3X_CONVERSION_WAIT_MS 20U

/*
 * Transport callbacks. Return 0 on success, non-zero on failure (for the
 * board implementation this is the raw status returned by IoTI2cWrite /
 * IoTI2cRead: 0 = IOT_SUCCESS, 0xFFFFFFFF = IOT_FAILURE).
 */
typedef struct {
    int (*write_cmd)(void *ctx, const uint8_t *data, size_t len);
    int (*read_data)(void *ctx, uint8_t *data, size_t len);
    void *ctx;
} sensor_transport_t;

typedef void (*sensor_delay_ms_fn)(uint32_t ms);

/* Service status codes. Kept disjoint from sht3x_status_t values. */
typedef enum {
    SENSOR_SVC_OK = 0,
    SENSOR_SVC_ERR_ARGUMENT = -16,
    SENSOR_SVC_ERR_CMD_WRITE = -17,
    SENSOR_SVC_ERR_READ = -18,
} sensor_svc_status_t;

typedef struct {
    uint32_t seq;               /* monotonic sample number assigned by caller */
    uint32_t uptime_ms;         /* trigger time (monotonic ms) */
    int cmd_status;             /* raw transport status of command write */
    int read_status;            /* raw transport status of 6-byte read */
    uint8_t command[2];         /* command bytes actually sent */
    uint8_t raw[SHT3X_FRAME_LEN]; /* bytes read from transport (valid only if raw_valid) */
    uint8_t raw_valid;          /* 1 when the 6-byte read reported success */
    uint8_t valid;              /* 1 only when status == SENSOR_SVC_OK */
    int status;                 /* SENSOR_SVC_* or SHT3X_* */
    uint8_t crc_t_ok;           /* CRC status of the temperature group */
    uint8_t crc_rh_ok;          /* CRC status of the humidity group */
    uint16_t raw_temperature;
    uint16_t raw_humidity;
    float temperature_c;
    float humidity_pct;
} sensor_sample_t;

/*
 * Tracks the latest valid sample separately from the current (possibly
 * failed) attempt. A failed attempt never overwrites or refreshes the
 * stored last-valid values or its sequence / timestamp.
 */
typedef struct {
    uint32_t total_samples;
    uint32_t valid_samples;
    uint32_t invalid_samples;
    uint32_t consecutive_failures;
    uint8_t has_last_valid;
    uint32_t last_valid_seq;
    uint32_t last_valid_uptime_ms;
    float last_temperature_c;
    float last_humidity_pct;
} sensor_state_t;

void sensor_state_init(sensor_state_t *state);
void sensor_state_commit(sensor_state_t *state, const sensor_sample_t *sample);

/* Age of the last valid sample relative to now_ms (wrap-safe unsigned); 0 if none. */
uint32_t sensor_state_age_ms(const sensor_state_t *state, uint32_t now_ms);

/*
 * Execute one complete measurement transaction and fill *sample.
 * Returns 0 when a valid sample was produced, otherwise the negative error
 * code that is also stored in sample->status. *sample is always reset first,
 * so stale values from a previous round can never leak into a failed round.
 */
int sensor_service_measure(const sensor_transport_t *transport,
                           sensor_delay_ms_fn delay_ms,
                           uint32_t seq,
                           uint32_t uptime_ms,
                           sensor_sample_t *sample);

/* Text name for service or codec status codes. */
const char *sensor_service_status_name(int status);

#endif /* SENSOR_SERVICE_H */
