/*
 * N1/N2/N3/N4: local E53-IA1 + E53-IS1 + E53-SF1 acquisition on BearPi-HM Nano 2.
 *
 * Sensors:
 *   SHT30  - temperature / humidity, I2C1 address 0x44 (existing driver reused)
 *   BH1750 - ambient light,       I2C1 address 0x23 (minimal driver in bh1750.c)
 *   IS1 PIR - human/heat motion,  GPIO10 input pull-up (driver in is1_pir.c)
 *   SF1 MQ-2 - ADC channel 5 voltage in mV; buzzer GPIO11/PWM3 (e53_sf1.c)
 *   Weight - N4 software simulation only (weight_sim.c), source=SIMULATED
 * Bus: I2C1, SDA=GPIO16, SCL=GPIO15, initialised once by sensor_board_init().
 *
 * By default this firmware is offline: it does not start Wi-Fi, SNTP or MQTT.
 * When built for IA1/IS1/SF1 with N5_NET_ENABLE (N5-C/N5-D), the sensor task
 * only pushes finished frames into the N5 ring buffer; a separate N5NetTask
 * owns network I/O so sampling stays at 1 Hz independently of network state.
 *
 * Serial log (115200, one round per second):
 *   [ENV] temp=25.6C humidity=58.2% light=320.4lux sht30=OK bh1750=OK
 *   [PIR] seq=12 state=IDLE gpio=10
 *   [SF1] seq=12 adc_mv=1234 adc=OK beep=OFF
 *   [N4] seq=12 uptime_ms=... time_valid=0 temp_c=25.6 temp_valid=1 ...
 * On failure the corresponding value is "--" or an explicit ERROR label; a
 * failed sensor never reuses its previous valid value. PIR is human/heat
 * motion only (not cat presence) and MQ-2 is reported as ADC mV only.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "cmsis_os2.h"
#include "ohos_init.h"

#include "n4_board_config.h"
#include "sensor_frame.h"
#include "weight_sim.h"

#if defined(N5_NET_ENABLE)
#if defined(N4_BOARD_ALL) || \
    !(N4_BOARD_USE_IA1 || N4_BOARD_USE_IS1 || N4_BOARD_USE_SF1)
#error "N5_NET_ENABLE requires the IA1, IS1 or SF1 board profile"
#endif
#include "n5_net.h"
#endif

#if defined(BUZZER_TEST_ENABLE)
#if !N4_BOARD_USE_SF1
#error "BUZZER_TEST_ENABLE requires the SF1 board profile"
#endif
#include "n5h_buzzer_test.h"
#endif

#if N4_BOARD_USE_IA1
#include "bh1750.h"
#include "sensor_service.h"
#include "sensor_transport.h"
#endif
#if N4_BOARD_USE_IS1
#include "is1_pir.h"
#endif
#if N4_BOARD_USE_SF1
#include "e53_sf1.h"
#endif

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

#if N4_BOARD_USE_IS1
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
#endif

#if N4_BOARD_USE_SF1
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
#endif

static const char *DataSourceName(pw_data_source_t source)
{
    switch (source) {
        case PW_SOURCE_HARDWARE:
            return "HARDWARE";
        case PW_SOURCE_SIMULATED:
            return "SIMULATED";
        case PW_SOURCE_NONE:
        default:
            return "NONE";
    }
}

static const char *PirStateName(pw_pir_state_t state)
{
    switch (state) {
        case PW_PIR_STATE_IDLE:
            return "IDLE";
        case PW_PIR_STATE_MOTION:
            return "MOTION";
        case PW_PIR_STATE_ERROR:
            return "ERROR";
        case PW_PIR_STATE_UNKNOWN:
        default:
            return "UNKNOWN";
    }
}

static void EnvSensorTask(void)
{
#if N4_BOARD_USE_IA1
    sensor_transport_t transport;
    sensor_state_t state;
    int bus_ready;
    int bus_init_status;
    int bh1750_ready = 0;
#endif
#if N4_BOARD_USE_IS1
    uint32_t pir_seq = 0U;
    int pir_ready = 0;
    is1_pir_status_t pir_init_status;
#endif
#if N4_BOARD_USE_SF1
    uint32_t sf1_seq = 0U;
    e53_sf1_status_t sf1_beep_init_status;
#endif
    weight_sim_t weight_sim;
    pw_sensor_frame_t frame;
    uint32_t freq = osKernelGetTickFreq();
    uint32_t period_ticks;
    uint32_t next_tick;
    uint32_t seq = 0U;
    uint32_t overruns = 0U;
    weight_sim_status_t weight_sim_init_status;

    if (freq == 0U) {
        freq = 100U; /* defensive fallback; SDK default is 100 Hz */
    }
    period_ticks = (uint32_t)(((uint64_t)ENV_SAMPLE_PERIOD_MS * (uint64_t)freq + 999ULL) / 1000ULL);
    if (period_ticks == 0U) {
        period_ticks = 1U;
    }

    printf("[N4] board=%s\n", N4_BOARD_NAME);

#if N4_BOARD_USE_IA1
    printf("[ENV] N1 local acquisition: SHT30=0x44 BH1750=0x23 I2C1 SDA=GPIO16 SCL=GPIO15\n");
#endif

#if N4_BOARD_USE_IS1
    pir_init_status = is1_pir_init();
    if (pir_init_status == IS1_PIR_OK) {
        pir_ready = 1;
        printf("[PIR] init OK gpio=10\n");
    } else {
        printf("[PIR] init FAIL: %s gpio=10\n", is1_pir_status_name(pir_init_status));
    }
#endif

#if N4_BOARD_USE_SF1
    /* SF1 buzzer defaults to OFF; ADC reads happen in the task loop below. */
    sf1_beep_init_status = e53_sf1_beep_init();
    if (sf1_beep_init_status == E53_SF1_OK) {
        printf("[SF1] init OK adc_ch=5 beep=OFF\n");
    } else {
        printf("[SF1] init FAIL beep: %s\n", e53_sf1_status_name(sf1_beep_init_status));
    }
#endif

#if N4_BOARD_USE_IA1
    bus_init_status = sensor_board_init();
    bus_ready = (bus_init_status == 0);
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
#endif

    weight_sim_init_status = weight_sim_init(&weight_sim);
    if (weight_sim_init_status == WEIGHT_SIM_OK) {
        printf("[N4] init OK frame=unified weight=FOOD/WATER source=SIMULATED\n");
    } else {
        printf("[N4] init FAIL weight_sim: %s\n", weight_sim_status_name(weight_sim_init_status));
    }
    pw_sensor_frame_init(&frame, 0U, 0U);

    /* Let the first continuous BH1750 conversion finish (<=180 ms) before reading. */
    next_tick = osKernelGetTickCount() + period_ticks;

    for (;;) {
#if N4_BOARD_USE_IA1
        char temp_text[16] = "--";
        char humidity_text[16] = "--";
        char light_text[20] = "--";
        char sht30_text[32] = "ERR_NO_BUS";
        const char *bh1750_text = "ERR_NO_BUS";
        float light_lux = 0.0f;
        sensor_sample_t sample;
        int measure_rc;
        int sht_valid;
        int sht_status;
        int env_status;
#endif
        char n4_temp_text[16];
        char n4_humidity_text[16];
        char n4_light_text[20];
        char n4_food_text[16];
        char n4_water_text[16];
        weight_sim_sample_t food_sample;
        weight_sim_sample_t water_sample;
        weight_sim_status_t food_status;
        weight_sim_status_t water_status;
#if N4_BOARD_USE_SF1
        e53_sf1_beep_state_t beep_state = E53_SF1_BEEP_OFF;
        e53_sf1_status_t beep_status;
        const char *beep_text = "ERROR";
        uint8_t beep_off = 0U;
#endif

        uint32_t start_tick = osKernelGetTickCount();
        uint32_t uptime_ms = TicksToMs(start_tick, freq);
        uint32_t now_tick;
        int32_t remain;

        seq++;
#if N4_BOARD_USE_IA1
        memset(&sample, 0, sizeof(sample));
#endif
        pw_sensor_frame_init(&frame, seq, uptime_ms);

#if N4_BOARD_USE_IA1
        if (bus_ready) {
            measure_rc = sensor_service_measure(&transport, sensor_board_delay_ms, seq, uptime_ms, &sample);
            sensor_state_commit(&state, &sample);
            sht_valid = (measure_rc == 0 && sample.valid != 0U);
            if (sht_valid) {
                (void)snprintf(sht30_text, sizeof(sht30_text), "OK");
                FormatFixed1(temp_text, sizeof(temp_text), ToTenths(sample.temperature_c));
                FormatFixed1(humidity_text, sizeof(humidity_text), ToTenths(sample.humidity_pct));
                (void)pw_sensor_frame_set_temperature(&frame, sample.temperature_c, 0, PW_SOURCE_HARDWARE);
                (void)pw_sensor_frame_set_humidity(&frame, sample.humidity_pct, 0, PW_SOURCE_HARDWARE);
            } else {
                sht_status = (sample.status != 0) ? sample.status : measure_rc;
                if (sht_status == 0) {
                    sht_status = SENSOR_SVC_ERR_READ;
                }
                (void)snprintf(sht30_text, sizeof(sht30_text), "ERR:%s", sensor_service_status_name(sample.status));
                (void)pw_sensor_frame_set_temperature(&frame, 0.0f, sht_status, PW_SOURCE_HARDWARE);
                (void)pw_sensor_frame_set_humidity(&frame, 0.0f, sht_status, PW_SOURCE_HARDWARE);
            }

            if (bh1750_ready) {
                bh1750_status_t read_status = bh1750_read(&light_lux);
                if (read_status == BH1750_OK) {
                    bh1750_text = bh1750_status_name(read_status);
                    FormatFixed1(light_text, sizeof(light_text), ToTenths(light_lux));
                    (void)pw_sensor_frame_set_light(&frame, light_lux, 0, PW_SOURCE_HARDWARE);
                } else {
                    bh1750_text = bh1750_status_name(read_status);
                    bh1750_ready = 0; /* re-initialise on the next round */
                    (void)pw_sensor_frame_set_light(&frame, 0.0f, (int)read_status, PW_SOURCE_HARDWARE);
                }
            } else {
                bh1750_status_t init_status = bh1750_init();
                if (init_status == BH1750_OK) {
                    bh1750_ready = 1;
                    bh1750_text = "STARTING"; /* next sample period will read the first conversion */
                    (void)pw_sensor_frame_set_light(&frame, 0.0f, PW_FRAME_STATUS_UNSET, PW_SOURCE_HARDWARE);
                } else {
                    bh1750_text = bh1750_status_name(init_status);
                    (void)pw_sensor_frame_set_light(&frame, 0.0f, (int)init_status, PW_SOURCE_HARDWARE);
                }
            }
        } else {
            env_status = (bus_init_status != 0) ? bus_init_status : (int)PW_FRAME_ERR_ARGUMENT;
            (void)pw_sensor_frame_set_temperature(&frame, 0.0f, env_status, PW_SOURCE_HARDWARE);
            (void)pw_sensor_frame_set_humidity(&frame, 0.0f, env_status, PW_SOURCE_HARDWARE);
            (void)pw_sensor_frame_set_light(&frame, 0.0f, env_status, PW_SOURCE_HARDWARE);
        }

        printf("[ENV] temp=%sC humidity=%s%% light=%slux sht30=%s bh1750=%s\n",
               temp_text, humidity_text, light_text, sht30_text, bh1750_text);
#endif

#if N4_BOARD_USE_IS1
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
                pw_pir_state_t frame_pir = (level == IS1_PIR_LEVEL_MOTION) ?
                    PW_PIR_STATE_MOTION : PW_PIR_STATE_IDLE;
                (void)pw_sensor_frame_set_pir(&frame, frame_pir, 0, PW_SOURCE_HARDWARE);
                printf("[PIR] seq=%lu state=%s gpio=10\n",
                       (unsigned long)pir_seq,
                       (level == IS1_PIR_LEVEL_MOTION) ? "MOTION" : "IDLE");
            } else {
                (void)pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_ERROR, (int)read_status, PW_SOURCE_HARDWARE);
                printf("[PIR] seq=%lu state=ERROR reason=%s\n",
                       (unsigned long)pir_seq, PirErrorReason(read_status));
                pir_ready = 0;
            }
        } else {
            (void)pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_ERROR, (int)pir_init_status, PW_SOURCE_HARDWARE);
            printf("[PIR] seq=%lu state=ERROR reason=INIT\n", (unsigned long)pir_seq);
        }
#endif

#if N4_BOARD_USE_SF1
        sf1_seq++;
        beep_status = e53_sf1_beep_get_state(&beep_state);
        if (beep_status == E53_SF1_OK) {
            beep_off = (beep_state == E53_SF1_BEEP_OFF) ? 1U : 0U;
            beep_text = (beep_state == E53_SF1_BEEP_OFF) ? "OFF" : "ON";
        }
        {
            e53_sf1_adc_sample_t adc_sample = { 0U };
            e53_sf1_status_t adc_status = e53_sf1_read_adc(&adc_sample);
            if (adc_status == E53_SF1_OK) {
                (void)pw_sensor_frame_set_mq2_adc(&frame, adc_sample.adc_mv, 0, PW_SOURCE_HARDWARE);
                printf("[SF1] seq=%lu adc_mv=%lu adc=OK beep=%s\n",
                       (unsigned long)sf1_seq,
                       (unsigned long)adc_sample.adc_mv,
                       beep_text);
            } else {
                (void)pw_sensor_frame_set_mq2_adc(&frame, 0U, (int)adc_status, PW_SOURCE_HARDWARE);
                printf("[SF1] seq=%lu adc_mv=-- adc=ERROR reason=%s beep=%s\n",
                       (unsigned long)sf1_seq, Sf1ErrorReason(adc_status), beep_text);
            }
        }
        (void)pw_sensor_frame_set_beep_off(&frame, beep_off,
            (beep_status == E53_SF1_OK) ? 0 : (int)beep_status, PW_SOURCE_HARDWARE);
#endif

        food_status = weight_sim_read(&weight_sim, WEIGHT_SIM_CHANNEL_FOOD, &food_sample);
        (void)pw_sensor_frame_set_food_weight(&frame, food_sample.weight_g,
            (food_status == WEIGHT_SIM_OK) ? 0 : (int)food_status, PW_SOURCE_SIMULATED);
        water_status = weight_sim_read(&weight_sim, WEIGHT_SIM_CHANNEL_WATER, &water_sample);
        (void)pw_sensor_frame_set_water_weight(&frame, water_sample.weight_g,
            (water_status == WEIGHT_SIM_OK) ? 0 : (int)water_status, PW_SOURCE_SIMULATED);

        FormatFixed1(n4_temp_text, sizeof(n4_temp_text), ToTenths(frame.temp_c));
        FormatFixed1(n4_humidity_text, sizeof(n4_humidity_text), ToTenths(frame.humidity_pct));
        FormatFixed1(n4_light_text, sizeof(n4_light_text), ToTenths(frame.light_lux));
        FormatFixed1(n4_food_text, sizeof(n4_food_text), ToTenths(frame.food_g));
        FormatFixed1(n4_water_text, sizeof(n4_water_text), ToTenths(frame.water_g));
        printf("[N4] seq=%lu uptime_ms=%lu time_valid=%u "
               "temp_c=%s temp_valid=%u temp_source=%s temp_status=%d "
               "humidity_pct=%s humidity_valid=%u humidity_source=%s humidity_status=%d "
               "light_lux=%s light_valid=%u light_source=%s light_status=%d "
               "pir_state=%s pir_valid=%u pir_source=%s pir_status=%d "
               "mq2_adc_mv=%lu mq2_valid=%u mq2_source=%s mq2_status=%d "
               "food_g=%s food_valid=%u food_source=%s food_status=%d "
               "water_g=%s water_valid=%u water_source=%s water_status=%d "
               "beep_off=%u beep_valid=%u beep_source=%s beep_status=%d\n",
               (unsigned long)frame.seq,
               (unsigned long)frame.uptime_ms,
               (unsigned int)frame.time_valid,
               n4_temp_text,
               (unsigned int)frame.temp_meta.valid,
               DataSourceName(frame.temp_meta.source),
               frame.temp_meta.status,
               n4_humidity_text,
               (unsigned int)frame.humidity_meta.valid,
               DataSourceName(frame.humidity_meta.source),
               frame.humidity_meta.status,
               n4_light_text,
               (unsigned int)frame.light_meta.valid,
               DataSourceName(frame.light_meta.source),
               frame.light_meta.status,
               PirStateName(frame.pir_state),
               (unsigned int)frame.pir_meta.valid,
               DataSourceName(frame.pir_meta.source),
               frame.pir_meta.status,
               (unsigned long)frame.mq2_adc_mv,
               (unsigned int)frame.mq2_adc_meta.valid,
               DataSourceName(frame.mq2_adc_meta.source),
               frame.mq2_adc_meta.status,
               n4_food_text,
               (unsigned int)frame.food_meta.valid,
               DataSourceName(frame.food_meta.source),
               frame.food_meta.status,
               n4_water_text,
               (unsigned int)frame.water_meta.valid,
               DataSourceName(frame.water_meta.source),
               frame.water_meta.status,
               (unsigned int)frame.beep_off,
               (unsigned int)frame.beep_meta.valid,
               DataSourceName(frame.beep_meta.source),
               frame.beep_meta.status);

#if defined(N5_NET_ENABLE)
        {
            n5_net_status_t net_status = n5_net_submit_frame(&frame);
            if (net_status == N5_NET_FULL) {
                printf("[N4] WARN n5 ring full; frame dropped\n");
            } else if (net_status != N5_NET_OK) {
                printf("[N4] WARN n5 submit failed: %s\n", n5_net_status_name(net_status));
            }
        }
#endif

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

#if defined(N5_NET_ENABLE)
    if (n5_net_start() != N5_NET_OK) {
        printf("[N5] failed to start network task; sensor acquisition continues\n");
    }
#endif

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
#if defined(BUZZER_TEST_ENABLE)
    if (n5h_buzzer_test_start() != 0) {
        printf("[BUZZER_TEST] failed to start test mode; beep remains OFF\n");
    }
#endif
}

APP_FEATURE_INIT(EnvSensorEntry);
