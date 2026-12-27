#include <stddef.h>
#include <stdint.h>

#include "iot_adc.h"
#include "iot_errno.h"
#include "iot_gpio.h"
#include "iot_gpio_ex.h"
#include "iot_pwm.h"

#include "e53_sf1.h"

#define E53_SF1_ADC_CHANNEL 5U
#define E53_SF1_ADC_RST_CNT 0xffU

#define E53_SF1_BEEP_GPIO 11U
#define E53_SF1_PWM_PORT 3U
#define E53_SF1_PWM_DUTY 50U
#define E53_SF1_PWM_FREQ 4000U

static int g_beep_ready = 0;
static e53_sf1_beep_state_t g_beep_state = E53_SF1_BEEP_OFF;

e53_sf1_status_t e53_sf1_read_adc(e53_sf1_adc_sample_t *sample)
{
    unsigned int data = 0U;
    unsigned int ret;

    if (sample == NULL) {
        return E53_SF1_ERR_ARGUMENT;
    }
    ret = IoTAdcRead(E53_SF1_ADC_CHANNEL, &data, IOT_ADC_EQU_MODEL_8,
                     IOT_ADC_CUR_BAIS_DEFAULT, E53_SF1_ADC_RST_CNT);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_ADC_READ;
    }
    if (data > E53_SF1_ADC_MAX_MV) {
        return E53_SF1_ERR_ADC_RANGE;
    }
    /* WS63 board HAL already converts the 14-bit code to averaged mV. */
    sample->adc_mv = (uint32_t)data;
    return E53_SF1_OK;
}

e53_sf1_status_t e53_sf1_beep_init(void)
{
    unsigned int ret;

    if (g_beep_ready) {
        if (g_beep_state == E53_SF1_BEEP_ON) {
            ret = IoTPwmStop(E53_SF1_PWM_PORT);
            if (ret != IOT_SUCCESS) {
                return E53_SF1_ERR_PWM_STOP;
            }
            g_beep_state = E53_SF1_BEEP_OFF;
        }
        return E53_SF1_OK;
    }

    ret = IoTGpioInit(E53_SF1_BEEP_GPIO);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_PWM_INIT;
    }
    ret = IoTGpioSetFunc(E53_SF1_BEEP_GPIO, (unsigned char)IOT_GPIO_FUNC_GPIO_11_PWM3_OUT);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_PWM_INIT;
    }
    ret = IoTGpioSetDir(E53_SF1_BEEP_GPIO, IOT_GPIO_DIR_OUT);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_PWM_INIT;
    }
    ret = IoTPwmInit(E53_SF1_PWM_PORT);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_PWM_INIT;
    }
    ret = IoTPwmStop(E53_SF1_PWM_PORT);
    if (ret != IOT_SUCCESS) {
        return E53_SF1_ERR_PWM_INIT;
    }
    g_beep_state = E53_SF1_BEEP_OFF;
    g_beep_ready = 1;
    return E53_SF1_OK;
}

e53_sf1_status_t e53_sf1_beep_set(e53_sf1_beep_state_t state)
{
    unsigned int ret;

    if (state != E53_SF1_BEEP_OFF && state != E53_SF1_BEEP_ON) {
        return E53_SF1_ERR_ARGUMENT;
    }
    if (!g_beep_ready) {
        return E53_SF1_ERR_NOT_INIT;
    }
    if (state == g_beep_state) {
        return E53_SF1_OK;
    }
    if (state == E53_SF1_BEEP_ON) {
        ret = IoTPwmStart(E53_SF1_PWM_PORT, E53_SF1_PWM_DUTY, E53_SF1_PWM_FREQ);
        if (ret != IOT_SUCCESS) {
            return E53_SF1_ERR_PWM_START;
        }
    } else {
        ret = IoTPwmStop(E53_SF1_PWM_PORT);
        if (ret != IOT_SUCCESS) {
            return E53_SF1_ERR_PWM_STOP;
        }
    }
    g_beep_state = state;
    return E53_SF1_OK;
}

e53_sf1_status_t e53_sf1_beep_get_state(e53_sf1_beep_state_t *state)
{
    if (state == NULL) {
        return E53_SF1_ERR_ARGUMENT;
    }
    if (!g_beep_ready) {
        return E53_SF1_ERR_NOT_INIT;
    }
    *state = g_beep_state;
    return E53_SF1_OK;
}

const char *e53_sf1_status_name(e53_sf1_status_t status)
{
    switch (status) {
        case E53_SF1_OK:
            return "OK";
        case E53_SF1_ERR_ARGUMENT:
            return "ERR_ARGUMENT";
        case E53_SF1_ERR_ADC_READ:
            return "ERR_ADC_READ";
        case E53_SF1_ERR_PWM_INIT:
            return "ERR_PWM_INIT";
        case E53_SF1_ERR_PWM_START:
            return "ERR_PWM_START";
        case E53_SF1_ERR_PWM_STOP:
            return "ERR_PWM_STOP";
        case E53_SF1_ERR_ADC_RANGE:
            return "ERR_ADC_RANGE";
        case E53_SF1_ERR_NOT_INIT:
            return "ERR_NOT_INIT";
        default:
            return "ERR_UNKNOWN";
    }
}
