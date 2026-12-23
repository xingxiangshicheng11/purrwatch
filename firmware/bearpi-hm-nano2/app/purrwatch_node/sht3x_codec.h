/*
 * Lab 02: SHT3x codec (platform independent)
 * Board: BearPi-HM Nano 2 + E53_IA1 (SHT30)
 *
 * Pure byte-level decoding: CRC-8 and physical-unit conversion only.
 * This module never touches I2C or any SDK API, so it can be unit-tested
 * on a host and reused on the target board.
 */
#ifndef SHT3X_CODEC_H
#define SHT3X_CODEC_H

#include <stddef.h>
#include <stdint.h>

#define SHT3X_FRAME_LEN 6U

/* Status codes of the codec. Values are kept disjoint from sensor_service codes. */
typedef enum {
    SHT3X_OK = 0,
    SHT3X_ERR_ARGUMENT = -1,
    SHT3X_ERR_LENGTH = -2,
    SHT3X_ERR_CRC_T = -3,
    SHT3X_ERR_CRC_RH = -4,
} sht3x_status_t;

typedef struct {
    uint8_t valid;              /* 1 only if length and both CRCs are valid */
    int status;                 /* sht3x_status_t */
    uint16_t raw_temperature;   /* ST, big-endian assembly of bytes 0..1 */
    uint16_t raw_humidity;      /* SRH, big-endian assembly of bytes 3..4 */
    float temperature_c;        /* degC, valid only when valid == 1 */
    float humidity_pct;         /* %RH, valid only when valid == 1 */
} sht3x_measurement_t;

/*
 * SHT3x CRC-8: polynomial 0x31 (x^8 + x^5 + x^4 + 1), init 0xFF,
 * no input/output reflection, xorout 0x00. Datasheet vector: BE EF -> 92.
 */
uint8_t sht3x_crc8(const uint8_t *data, size_t len);

/*
 * Decode one 6-byte SHT3x frame:
 *   [0] T_MSB, [1] T_LSB, [2] CRC_T, [3] RH_MSB, [4] RH_LSB, [5] CRC_RH
 * Returns 1 and fills *out (valid = 1) only when len == 6 and both CRCs pass.
 * Returns 0 otherwise; *out is reset (valid = 0, numeric fields = 0) and
 * out->status tells the first failing check.
 */
int sht3x_decode_6bytes(const uint8_t *frame, size_t len, sht3x_measurement_t *out);

/* Clear a measurement structure safely (NULL is accepted). */
void sht3x_measurement_reset(sht3x_measurement_t *measurement);

/* Text name for a codec status code. */
const char *sht3x_status_name(int status);

#endif /* SHT3X_CODEC_H */
