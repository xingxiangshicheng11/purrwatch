#include <stddef.h>

#include "iot_errno.h"
#include "iot_gpio.h"
#include "iot_gpio_ex.h"

#include "is1_pir.h"

#define IS1_PIR_GPIO 10U

is1_pir_status_t is1_pir_init(void)
{
    unsigned int ret;

    ret = IoTGpioInit(IS1_PIR_GPIO);
    if (ret != IOT_SUCCESS) {
        return IS1_PIR_ERR_INIT;
    }
    ret = IoTGpioSetFunc(IS1_PIR_GPIO, (unsigned char)IOT_GPIO_FUNC_GPIO_10_GPIO);
    if (ret != IOT_SUCCESS) {
        return IS1_PIR_ERR_INIT;
    }
    ret = IoTGpioSetDir(IS1_PIR_GPIO, IOT_GPIO_DIR_IN);
    if (ret != IOT_SUCCESS) {
        return IS1_PIR_ERR_INIT;
    }
    ret = IoTGpioSetPull(IS1_PIR_GPIO, IOT_GPIO_PULL_UP);
    if (ret != IOT_SUCCESS) {
        return IS1_PIR_ERR_INIT;
    }
    return IS1_PIR_OK;
}

is1_pir_status_t is1_pir_read(is1_pir_level_t *level)
{
    IotGpioValue value = IOT_GPIO_VALUE0;
    unsigned int ret;

    if (level == NULL) {
        return IS1_PIR_ERR_ARGUMENT;
    }
    ret = IoTGpioGetInputVal(IS1_PIR_GPIO, &value);
    if (ret != IOT_SUCCESS) {
        return IS1_PIR_ERR_READ;
    }
    switch (value) {
        case IOT_GPIO_VALUE0:
            *level = IS1_PIR_LEVEL_IDLE;
            return IS1_PIR_OK;
        case IOT_GPIO_VALUE1:
            *level = IS1_PIR_LEVEL_MOTION;
            return IS1_PIR_OK;
        default:
            return IS1_PIR_ERR_READ;
    }
}

const char *is1_pir_status_name(is1_pir_status_t status)
{
    switch (status) {
        case IS1_PIR_OK:
            return "OK";
        case IS1_PIR_ERR_ARGUMENT:
            return "ERR_ARGUMENT";
        case IS1_PIR_ERR_INIT:
            return "ERR_INIT";
        case IS1_PIR_ERR_READ:
            return "ERR_READ";
        default:
            return "ERR_UNKNOWN";
    }
}
