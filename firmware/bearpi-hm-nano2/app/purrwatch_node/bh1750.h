/*
 * Minimal BH1750 ambient light driver for BearPi-HM Nano 2 + E53-IA1.
 *
 * The I2C1 bus (GPIO15 SCL / GPIO16 SDA) must already be initialised by
 * sensor_board_init() before calling these functions. BH1750 is on the same
 * bus as SHT30 and uses 7-bit address 0x23.
 *
 * bh1750_init() sends power-on and continuous high-resolution mode commands.
 * The first conversion needs up to 180 ms (datasheet / vendor example); this
 * driver deliberately does not sleep for it. The caller must wait before the
 * first bh1750_read() (the N1 task reads at 1 s intervals).
 */
#ifndef BH1750_H
#define BH1750_H

#include <stdint.h>

typedef enum {
    BH1750_OK = 0,
    BH1750_ERR_ARGUMENT = -1,
    BH1750_ERR_WRITE = -2,
    BH1750_ERR_READ = -3,
    BH1750_ERR_SATURATED = -4
} bh1750_status_t;

/* Start power-on + continuous high-resolution mode (no blocking delay). */
bh1750_status_t bh1750_init(void);

/*
 * Read the latest two-byte result and convert it with lux = raw / 1.2.
 * A failed I2C transfer is reported as an error and never returns 0 lux.
 * A raw value of 0xFFFF is reported as saturated/abnormal rather than lux.
 */
bh1750_status_t bh1750_read(float *lux);

/* Stable ASCII status label used in [ENV] serial logs. */
const char *bh1750_status_name(bh1750_status_t status);

#endif /* BH1750_H */
