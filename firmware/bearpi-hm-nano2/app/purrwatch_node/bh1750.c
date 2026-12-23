#include <stdint.h>
#include <stddef.h>

#include "iot_errno.h"
#include "iot_i2c.h"

#include "bh1750.h"
#include "sensor_transport.h"

#define BH1750_I2C_ID SENSOR_BOARD_I2C_ID
#define BH1750_I2C_ADDRESS 0x23U
#define BH1750_CMD_POWER_ON 0x01U
#define BH1750_CMD_CONTINUOUS_HRES 0x10U
#define BH1750_LUX_PER_COUNT 1.2f
#define BH1750_RAW_SATURATED 0xFFFFU

static bh1750_status_t Bh1750WriteCommand(uint8_t command)
{
    unsigned int ret = IoTI2cWrite(BH1750_I2C_ID, BH1750_I2C_ADDRESS, &command, 1U);
    return (ret == IOT_SUCCESS) ? BH1750_OK : BH1750_ERR_WRITE;
}

bh1750_status_t bh1750_init(void)
{
    bh1750_status_t status;

    status = Bh1750WriteCommand(BH1750_CMD_POWER_ON);
    if (status != BH1750_OK) {
        return status;
    }
    return Bh1750WriteCommand(BH1750_CMD_CONTINUOUS_HRES);
}

bh1750_status_t bh1750_read(float *lux)
{
    uint8_t raw_bytes[2] = { 0 };
    uint16_t raw;
    unsigned int ret;

    if (lux == NULL) {
        return BH1750_ERR_ARGUMENT;
    }
    ret = IoTI2cRead(BH1750_I2C_ID, BH1750_I2C_ADDRESS, raw_bytes, sizeof(raw_bytes));
    if (ret != IOT_SUCCESS) {
        return BH1750_ERR_READ;
    }
    raw = (uint16_t)(((uint16_t)raw_bytes[0] << 8) | (uint16_t)raw_bytes[1]);
    if (raw == BH1750_RAW_SATURATED) {
        return BH1750_ERR_SATURATED;
    }
    *lux = (float)raw / BH1750_LUX_PER_COUNT;
    return BH1750_OK;
}

const char *bh1750_status_name(bh1750_status_t status)
{
    switch (status) {
        case BH1750_OK:
            return "OK";
        case BH1750_ERR_ARGUMENT:
            return "ERR_ARGUMENT";
        case BH1750_ERR_WRITE:
            return "ERR_WRITE";
        case BH1750_ERR_READ:
            return "ERR_READ";
        case BH1750_ERR_SATURATED:
            return "ERR_SATURATED";
        default:
            return "ERR_UNKNOWN";
    }
}
