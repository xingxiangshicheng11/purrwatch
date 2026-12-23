/*
 * Lab 02: board transport layer for BearPi-HM Nano 2 + E53_IA1 (SHT30)
 *
 * Bus mapping follows the vendor E53_IA1 example shipped in the frozen SDK:
 *   I2C controller : I2C1 (id = 1), 400 kHz
 *   SDA            : GPIO16, pin function value 2 (I2C1_SDA)
 *   SCL            : GPIO15, pin function value 2 (I2C1_SCL)
 *   SHT30 address  : 0x44 (7-bit address, passed as-is to IoTI2c*)
 * Supply voltage, pull-up resistors and ADDR strapping must be confirmed
 * against the real E53_IA1 board before claiming hardware acceptance.
 */
#ifndef SENSOR_TRANSPORT_H
#define SENSOR_TRANSPORT_H

#include "sensor_service.h"

#define SENSOR_BOARD_I2C_ID 1U
#define SENSOR_BOARD_I2C_BAUDRATE 400000U
#define SENSOR_BOARD_SHT30_ADDR 0x44U
#define SENSOR_BOARD_I2C_SDA_GPIO 16U
#define SENSOR_BOARD_I2C_SCL_GPIO 15U
#define SENSOR_BOARD_I2C_PIN_FUNC 2U

/*
 * Initialise GPIO15/16 pin multiplexing and I2C1.
 * Returns 0 on success, or the raw non-zero status from the IoT API.
 */
int sensor_board_init(void);

/* Fill a transport object with the board I2C callbacks (ctx = NULL). */
void sensor_board_fill_transport(sensor_transport_t *transport);

/* Blocking delay used between command write and data read. */
void sensor_board_delay_ms(uint32_t ms);

#endif /* SENSOR_TRANSPORT_H */
