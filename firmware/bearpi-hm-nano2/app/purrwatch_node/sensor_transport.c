/*
 * Lab 02: board transport layer for BearPi-HM Nano 2 + E53_IA1 (SHT30)
 *
 * Only this file depends on the OpenHarmony IoT peripheral APIs. The codec
 * (sht3x_codec.c) and the measurement service (sensor_service.c) stay
 * platform independent and can be tested on a PC.
 */
#include <stdint.h>

#include "cmsis_os2.h"
#include "iot_errno.h"
#include "iot_gpio.h"
#include "iot_gpio_ex.h"
#include "iot_i2c.h"

#include "sensor_transport.h"

static unsigned int InitPin(unsigned int gpio, unsigned char func)
{
    unsigned int ret = IoTGpioInit(gpio);
    if (ret != IOT_SUCCESS) {
        return ret;
    }
    return IoTGpioSetFunc(gpio, func);
}

/* Raw-status adapter: 0 = success, non-zero = IOT_FAILURE / device error. */
static int BoardWriteCmd(void *ctx, const uint8_t *data, size_t len)
{
    unsigned int ret;
    (void)ctx;

    if (data == NULL || len == 0U) {
        return (int)IOT_FAILURE;
    }
    ret = IoTI2cWrite(SENSOR_BOARD_I2C_ID, SENSOR_BOARD_SHT30_ADDR, data,
                      (unsigned int)len);
    return (ret == IOT_SUCCESS) ? 0 : (int)ret;
}

static int BoardReadData(void *ctx, uint8_t *data, size_t len)
{
    unsigned int ret;
    (void)ctx;

    if (data == NULL || len == 0U) {
        return (int)IOT_FAILURE;
    }
    ret = IoTI2cRead(SENSOR_BOARD_I2C_ID, SENSOR_BOARD_SHT30_ADDR, data,
                     (unsigned int)len);
    return (ret == IOT_SUCCESS) ? 0 : (int)ret;
}

int sensor_board_init(void)
{
    unsigned int ret;

    /* GPIO16 -> I2C1_SDA, GPIO15 -> I2C1_SCL (vendor E53_IA1 pin mapping). */
    ret = InitPin(SENSOR_BOARD_I2C_SDA_GPIO, (unsigned char)SENSOR_BOARD_I2C_PIN_FUNC);
    if (ret != IOT_SUCCESS) {
        return (int)ret;
    }
    ret = InitPin(SENSOR_BOARD_I2C_SCL_GPIO, (unsigned char)SENSOR_BOARD_I2C_PIN_FUNC);
    if (ret != IOT_SUCCESS) {
        return (int)ret;
    }
    ret = IoTI2cInit(SENSOR_BOARD_I2C_ID, SENSOR_BOARD_I2C_BAUDRATE);
    if (ret != IOT_SUCCESS) {
        return (int)ret;
    }
    return 0;
}

void sensor_board_fill_transport(sensor_transport_t *transport)
{
    if (transport == NULL) {
        return;
    }
    transport->write_cmd = BoardWriteCmd;
    transport->read_data = BoardReadData;
    transport->ctx = NULL;
}

void sensor_board_delay_ms(uint32_t ms)
{
    uint32_t freq = osKernelGetTickFreq();
    uint32_t ticks;

    if (freq == 0U) {
        freq = 100U; /* SDK default tick frequency fallback */
    }
    ticks = (uint32_t)(((uint64_t)ms * (uint64_t)freq + 999ULL) / 1000ULL);
    if (ticks == 0U) {
        ticks = 1U;
    }
    (void)osDelay(ticks);
}
