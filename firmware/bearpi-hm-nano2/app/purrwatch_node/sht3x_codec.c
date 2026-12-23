/*
 * Lab 02: SHT3x codec (platform independent)
 *
 * Reference: Sensirion SHT3x-DIS datasheet, CRC-8 parameters in table 20,
 * conversion formulas for ST / SRH. All arithmetic uses unsigned raw codes
 * and double precision intermediate values; integer division truncation is
 * avoided.
 */
#include "sht3x_codec.h"

uint8_t sht3x_crc8(const uint8_t *data, size_t len)
{
    uint8_t crc = 0xFFU;
    size_t i;
    unsigned int bit;

    if (data == NULL) {
        return 0U;
    }

    for (i = 0U; i < len; ++i) {
        crc ^= data[i];
        for (bit = 0U; bit < 8U; ++bit) {
            if ((crc & 0x80U) != 0U) {
                crc = (uint8_t)(((unsigned int)crc << 1) ^ 0x31U);
            } else {
                crc = (uint8_t)((unsigned int)crc << 1);
            }
        }
    }
    return crc;
}

void sht3x_measurement_reset(sht3x_measurement_t *measurement)
{
    if (measurement == NULL) {
        return;
    }
    measurement->valid = 0U;
    measurement->status = SHT3X_ERR_ARGUMENT;
    measurement->raw_temperature = 0U;
    measurement->raw_humidity = 0U;
    measurement->temperature_c = 0.0f;
    measurement->humidity_pct = 0.0f;
}

int sht3x_decode_6bytes(const uint8_t *frame, size_t len, sht3x_measurement_t *out)
{
    double temperature;
    double humidity;

    if (out == NULL) {
        return 0;
    }
    sht3x_measurement_reset(out);

    if (frame == NULL) {
        out->status = SHT3X_ERR_ARGUMENT;
        return 0;
    }
    if (len != SHT3X_FRAME_LEN) {
        out->status = SHT3X_ERR_LENGTH;
        return 0;
    }

    /* High byte first; cast to uint16_t avoids sign extension / narrow overflow. */
    out->raw_temperature = (uint16_t)(((uint16_t)frame[0] << 8) | (uint16_t)frame[1]);
    out->raw_humidity = (uint16_t)(((uint16_t)frame[3] << 8) | (uint16_t)frame[4]);

    /* Check temperature group first, then humidity group. */
    if (sht3x_crc8(&frame[0], 2U) != frame[2]) {
        out->status = SHT3X_ERR_CRC_T;
        return 0;
    }
    if (sht3x_crc8(&frame[3], 2U) != frame[5]) {
        out->status = SHT3X_ERR_CRC_RH;
        return 0;
    }

    temperature = -45.0 + 175.0 * ((double)out->raw_temperature / 65535.0);
    humidity = 100.0 * ((double)out->raw_humidity / 65535.0);

    out->temperature_c = (float)temperature;
    out->humidity_pct = (float)humidity;
    out->valid = 1U;
    out->status = SHT3X_OK;
    return 1;
}

const char *sht3x_status_name(int status)
{
    switch (status) {
        case SHT3X_OK:
            return "OK";
        case SHT3X_ERR_ARGUMENT:
            return "ARGUMENT";
        case SHT3X_ERR_LENGTH:
            return "LENGTH";
        case SHT3X_ERR_CRC_T:
            return "CRC_T";
        case SHT3X_ERR_CRC_RH:
            return "CRC_RH";
        default:
            return "UNKNOWN";
    }
}
