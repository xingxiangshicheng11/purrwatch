/*
 * N1/N2/N3: local E53-IA1 + E53-IS1 + E53-SF1 acquisition on BearPi-HM Nano 2.
 *
 * Sensors:
 *   SHT30  - temperature / humidity, I2C1 address 0x44 (existing driver reused)
 *   BH1750 - ambient light,       I2C1 address 0x23 (minimal driver in bh1750.c)
 *   IS1 PIR - human/heat motion,  GPIO10 input pull-up (driver in is1_pir.c)
 *   SF1 MQ-2 - ADC channel 5 voltage in mV; buzzer GPIO11/PWM3 (e53_sf1.c)
 * Bus: I2C1, SDA=GPIO16, SCL=GPIO15, initialised once by sensor_board_init().
 *
 * This local firmware is intentionally offline: it does not start Wi-Fi,
 * SNTP or MQTT. The existing MQTT node sources remain in this directory for
 * the later N5 integration stage and are not built by this BUILD.gn.
 *
 * Serial log (115200, one round per second):
 *   [ENV] temp=25.6C humidity=58.2% light=320.4lux sht30=OK bh1750=OK
 *   [PIR] seq=12 state=IDLE gpio=10
 *   [SF1] seq=12 adc_mv=1234 adc=OK beep=OFF
 * On failure the corresponding value is "--" or an explicit ERROR label; a
 * failed sensor never reuses its previous valid value.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "cmsis_os2.h"
#include "ohos_init.h"

#include "bh1750.h"
#include "e53_sf1.h"
#include "is1_pir.h"
#include "sensor_service.h"
#include "sensor_transport.h"

#define ENV_SAMPLE_PERIOD_MS 1000U
#define ENV_TASK_STACK_SIZE (1024U * 8U)
#define ENV_TASK_PRIO 25U

static int ToTenths(float value)
{
    if (value >= 0.0f) {
        return (int)(value * 10.0f + 0.5f);
    }
    return (int)(value * 10.0f - 0.5f);
}

/* Format a fixed-point value with one decimal using integer-only printf args. */
static void FormatFixed1(char *out, size_t out_len, int tenths)
{
    int magnitude = (tenths < 0) ? -tenths : tenths;

    (void)snprintf(out, out_len, "%s%d.%d", (tenths < 0) ? "-" : "", magnitude / 10, magnitude % 10);
}

static uint32_t TicksToMs(uint32_t ticks, uint32_t freq)
{
    return (uint32_t)(((uint64_t)ticks * 1000ULL) / (uint64_t)freq);
}

static const char *PirErrorReason(is1_pir_status_t status)
{
    switch (status) {
        case IS1_PIR_ERR_ARGUMENT:
            return "ARGUMENT";
        case IS1_PIR_ERR_INIT:
            return "INIT";
        case IS1_PIR_ERR_READ:
            return "READ";
        default:
            return "UNKNOWN";
    }
}

static const char *Sf1ErrorReason(e53_sf1_status_t status)
{
    switch (status) {
        case E53_SF1_ERR_ARGUMENT:
            return "ARGUMENT";
        case E53_SF1_ERR_ADC_READ:
            return "ADC_READ";
        case E53_SF1_ERR_ADC_RANGE:
            return "ADC_RANGE";
        default:
            return "UNKNOWN";
    }
}

static void EnvSensorTask(void)
{
    sensor_transport_t transport;
    sensor_state_t state;
    uint32_t freq = osKernelGetTickFreq();
    uint32_t period_ticks;
    uint32_t next_tick;
    uint32_t seq = 0U;
    uint32_t pir_seq = 0U;
    uint32_t sf1_seq = 0U;
    uint32_t overruns = 0U;
    int bus_ready;
    int bh1750_ready = 0;
    int pir_ready = 0;
    int sf1_beep_ready = 0;
    is1_pir_status_t pir_init_status;
    e53_sf1_status_t sf1_beep_init_status;

    if (freq == 0U) {
        freq = 100U; /* defensive fallback; SDK default is 100 Hz */
    }
    period_ticks = (uint32_t)(((uint64_t)ENV_SAMPLE_PERIOD_MS * (uint64_t)freq + 999ULL) / 1000ULL);
    if (period_ticks == 0U) {
        period_ticks = 1U;
    }

    printf("[ENV] N1 local acquisition: SHT30=0x44 BH1750=0x23 I2C1 SDA=GPIO16 SCL=GPIO15\n");

    /* PIR is independent of the IA1 I2C bus and is initialised unconditionally. */
    pir_init_status = is1_pir_init();
    if (pir_init_status == IS1_PIR_OK) {
        pir_ready = 1;
        printf("[PIR] init OK gpio=10\n");
    } else {
        printf("[PIR] init FAIL: %s gpio=10\n", is1_pir_status_name(pir_init_status));
    }

    /* SF1 buzzer defaults to OFF; ADC reads happen in the task loop below. */
    sf1_beep_init_status = e53_sf1_beep_init();
    if (sf1_beep_init_status == E53_SF1_OK) {
        sf1_beep_ready = 1;
        printf("[SF1] init OK adc_ch=5 beep=OFF\n");
    } else {
        printf("[SF1] init FAIL beep: %s\n", e53_sf1_status_name(sf1_beep_init_status));
    }

    bus_ready = (sensor_board_init() == 0);
    printf("[ENV] I2C1 init %s\n", bus_ready ? "OK" : "FAIL");
    if (bus_ready) {
        sensor_board_fill_transport(&transport);
        sensor_state_init(&state);
        bh1750_status_t init_status = bh1750_init();
        if (init_status == BH1750_OK) {
            bh1750_ready = 1;
            printf("[ENV] BH1750 init OK (continuous H-res; first read after one sample period)\n");
        } else {
            printf("[ENV] BH1750 init FAIL: %s\n", bh1750_status_name(init_status));
        }
    } else {
        memset(&transport, 0, sizeof(transport));
        memset(&state, 0, sizeof(state));
    }

    /* Let the first continuous BH1750 conversion finish (<=180 ms) before reading. */
    next_tick = osKernelGetTickCount() + period_ticks;

    for (;;) {
        char temp_text[16] = "--";
        char humidity_text[16] = "--";
        char light_text[20] = "--";
        char sht30_text[32] = "ERR_NO_BUS";
        const char *bh1750_text = "ERR_NO_BUS";
        float light_lux = 0.0f;
        sensor_sample_t sample;

        uint32_t start_tick = osKernelGetTickCount();
        uint32_t uptime_ms = TicksToMs(start_tick, freq);
        uint32_t now_tick;
        int32_t remain;
        int measure_rc;
        int sht_valid;

        seq++;
        memset(&sample, 0, sizeof(sample));

        if (bus_ready) {
            measure_rc = sensor_service_measure(&transport, sensor_board_delay_ms, seq, uptime_ms, &sample);
            sensor_state_commit(&state, &sample);
            sht_valid = (measure_rc == 0 && sample.valid != 0U);
            if (sht_valid) {
                (void)snprintf(sht30_text, sizeof(sht30_text), "OK");
                FormatFixed1(temp_text, sizeof(temp_text), ToTenths(sample.temperature_c));
                FormatFixed1(humidity_text, sizeof(humidity_text), ToTenths(sample.humidity_pct));
            } else {
                (void)snprintf(sht30_text, sizeof(sht30_text), "ERR:%s", sensor_service_status_name(sample.status));
            }

            if (bh1750_ready) {
                bh1750_status_t read_status = bh1750_read(&light_lux);
                if (read_status == BH1750_OK) {
                    bh1750_text = bh1750_status_name(read_status);
                    FormatFixed1(light_text, sizeof(light_text), ToTenths(light_lux));
                } else {
                    bh1750_text = bh1750_status_name(read_status);
                    bh1750_ready = 0; /* re-initialise on the next round */
                }
            } else {
                bh1750_status_t init_status = bh1750_init();
                if (init_status == BH1750_OK) {
                    bh1750_ready = 1;
                    bh1750_text = "STARTING"; /* next sample period will read the first conversion */
                } else {
                    bh1750_text = bh1750_status_name(init_status);
                }
            }
        }

        printf("[ENV] temp=%sC humidity=%s%% light=%slux sht30=%s bh1750=%s\n",
               temp_text, humidity_text, light_text, sht30_text, bh1750_text);

        pir_seq++;
        if (!pir_ready) {
            pir_init_status = is1_pir_init();
            if (pir_init_status == IS1_PIR_OK) {
                pir_ready = 1;
            }
        }
        if (pir_ready) {
            is1_pir_level_t level = IS1_PIR_LEVEL_IDLE;
            is1_pir_status_t read_status = is1_pir_read(&level);
            if (read_status == IS1_PIR_OK) {
                printf("[PIR] seq=%lu state=%s gpio=10\n",
                       (unsigned long)pir_seq,
                       (level == IS1_PIR_LEVEL_MOTION) ? "MOTION" : "IDLE");
            } else {
                printf("[PIR] seq=%lu state=ERROR reason=%s\n",
                       (unsigned long)pir_seq, PirErrorReason(read_status));
                pir_ready = 0;
            }
        } else {
            printf("[PIR] seq=%lu state=ERROR reason=INIT\n", (unsigned long)pir_seq);
        }

        sf1_seq++;
        {
            e53_sf1_adc_sample_t adc_sample = { 0U };
            e53_sf1_status_t adc_status = e53_sf1_read_adc(&adc_sample);
            const char *beep_text = sf1_beep_ready ? "OFF" : "ERROR";
            if (adc_status == E53_SF1_OK) {
                printf("[SF1] seq=%lu adc_mv=%lu adc=OK beep=%s\n",
                       (unsigned long)sf1_seq,
                       (unsigned long)adc_sample.adc_mv,
                       beep_text);
            } else {
                printf("[SF1] seq=%lu adc_mv=-- adc=ERROR reason=%s beep=%s\n",
                       (unsigned long)sf1_seq, Sf1ErrorReason(adc_status), beep_text);
            }
        }

        next_tick += period_ticks;
        now_tick = osKernelGetTickCount();
        remain = (int32_t)(next_tick - now_tick);
        if (remain > 0) {
            (void)osDelay((uint32_t)remain);
        } else {
            next_tick = now_tick;
            overruns++;
            printf("[ENV] WARN schedule overrun count=%lu\n", (unsigned long)overruns);
        }
    }
}

static void EnvSensorEntry(void)
{
    osThreadAttr_t attr;

    memset(&attr, 0, sizeof(attr));
    attr.name = "EnvSensorTask";
    attr.attr_bits = 0U;
    attr.cb_mem = NULL;
    attr.cb_size = 0U;
    attr.stack_mem = NULL;
    attr.stack_size = ENV_TASK_STACK_SIZE;
    attr.priority = ENV_TASK_PRIO;

    if (osThreadNew((osThreadFunc_t)EnvSensorTask, NULL, &attr) == NULL) {
        printf("[ENV] failed to create EnvSensorTask\n");
    }
}

APP_FEATURE_INIT(EnvSensorEntry);
