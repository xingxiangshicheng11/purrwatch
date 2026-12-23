/*
 * Lab 02: SHT30 measurement service (platform independent)
 */
#include <string.h>

#include "sensor_service.h"

static void SampleReset(sensor_sample_t *sample, uint32_t seq, uint32_t uptime_ms)
{
    memset(sample, 0, sizeof(*sample));
    sample->seq = seq;
    sample->uptime_ms = uptime_ms;
    sample->command[0] = SHT3X_CMD_SINGLE_SHOT_MSB;
    sample->command[1] = SHT3X_CMD_SINGLE_SHOT_LSB;
    sample->status = SENSOR_SVC_ERR_ARGUMENT;
}

void sensor_state_init(sensor_state_t *state)
{
    if (state == NULL) {
        return;
    }
    memset(state, 0, sizeof(*state));
}

void sensor_state_commit(sensor_state_t *state, const sensor_sample_t *sample)
{
    if (state == NULL || sample == NULL) {
        return;
    }

    state->total_samples++;
    if (sample->valid != 0U) {
        state->valid_samples++;
        state->consecutive_failures = 0U;
        state->has_last_valid = 1U;
        state->last_valid_seq = sample->seq;
        state->last_valid_uptime_ms = sample->uptime_ms;
        state->last_temperature_c = sample->temperature_c;
        state->last_humidity_pct = sample->humidity_pct;
    } else {
        state->invalid_samples++;
        if (state->consecutive_failures < UINT32_MAX) {
            state->consecutive_failures++;
        }
    }
}

uint32_t sensor_state_age_ms(const sensor_state_t *state, uint32_t now_ms)
{
    if (state == NULL || state->has_last_valid == 0U) {
        return 0U;
    }
    return now_ms - state->last_valid_uptime_ms;
}

int sensor_service_measure(const sensor_transport_t *transport,
                           sensor_delay_ms_fn delay_ms,
                           uint32_t seq,
                           uint32_t uptime_ms,
                           sensor_sample_t *sample)
{
    int write_status;
    int read_status;
    int decoded;
    sht3x_measurement_t measurement;

    if (sample == NULL) {
        return SENSOR_SVC_ERR_ARGUMENT;
    }
    SampleReset(sample, seq, uptime_ms);

    if (transport == NULL || transport->write_cmd == NULL ||
        transport->read_data == NULL || delay_ms == NULL) {
        sample->status = SENSOR_SVC_ERR_ARGUMENT;
        return sample->status;
    }

    /* Stage 1: send single-shot command. */
    write_status = transport->write_cmd(transport->ctx, sample->command,
                                        sizeof(sample->command));
    sample->cmd_status = write_status;
    if (write_status != 0) {
        sample->status = SENSOR_SVC_ERR_CMD_WRITE;
        return sample->status;
    }

    /* Stage 2: wait for conversion (bounded fixed wait, >= datasheet max). */
    delay_ms(SHT3X_CONVERSION_WAIT_MS);

    /* Stage 3: read exactly 6 bytes into a zeroed buffer. */
    memset(sample->raw, 0, sizeof(sample->raw));
    read_status = transport->read_data(transport->ctx, sample->raw,
                                       sizeof(sample->raw));
    sample->read_status = read_status;
    if (read_status != 0) {
        /* The buffer may contain partial data; raw_valid = 0 forbids decoding it. */
        sample->status = SENSOR_SVC_ERR_READ;
        return sample->status;
    }
    sample->raw_valid = 1U;

    /* Stage 4: decode only via the platform-independent codec. */
    sht3x_measurement_reset(&measurement);
    decoded = sht3x_decode_6bytes(sample->raw, sizeof(sample->raw), &measurement);

    /* Record both CRC results independently for logging / diagnosis. */
    sample->crc_t_ok = (uint8_t)(sht3x_crc8(&sample->raw[0], 2U) == sample->raw[2]);
    sample->crc_rh_ok = (uint8_t)(sht3x_crc8(&sample->raw[3], 2U) == sample->raw[5]);

    sample->raw_temperature = measurement.raw_temperature;
    sample->raw_humidity = measurement.raw_humidity;
    sample->temperature_c = measurement.temperature_c;
    sample->humidity_pct = measurement.humidity_pct;
    sample->valid = measurement.valid;
    sample->status = measurement.status;

    return (decoded != 0) ? SENSOR_SVC_OK : measurement.status;
}

const char *sensor_service_status_name(int status)
{
    switch (status) {
        case SENSOR_SVC_OK:
            return "OK";
        case SENSOR_SVC_ERR_ARGUMENT:
            return "ARGUMENT";
        case SENSOR_SVC_ERR_CMD_WRITE:
            return "CMD_WRITE";
        case SENSOR_SVC_ERR_READ:
            return "READ";
        default:
            return sht3x_status_name(status);
    }
}
