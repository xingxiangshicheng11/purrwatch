/*
 * Unified sensor frame for BearPi-HM Nano 2 local acquisition (N4).
 *
 * Every measurement field carries independent validity, source and module
 * status so that failed fields never reuse stale values. MQ-2 data is stored
 * only as an uncalibrated ADC voltage in millivolts; this module never
 * computes PPM. PIR data represents human/heat motion only, not cat presence.
 */
#ifndef SENSOR_FRAME_H
#define SENSOR_FRAME_H

#include <stdint.h>

#define PW_MQ2_ADC_MAX_MV 3600U
#define PW_FRAME_STATUS_UNSET (-1000)

typedef enum {
    PW_SOURCE_NONE = 0,
    PW_SOURCE_HARDWARE,
    PW_SOURCE_SIMULATED
} pw_data_source_t;

typedef struct {
    uint8_t valid;          /* 1 only when status == 0 and the value is usable */
    pw_data_source_t source;
    int status;             /* owning module status code */
} pw_field_meta_t;

typedef enum {
    PW_PIR_STATE_UNKNOWN = 0,
    PW_PIR_STATE_IDLE,
    PW_PIR_STATE_MOTION,
    PW_PIR_STATE_ERROR
} pw_pir_state_t;

typedef enum {
    PW_FRAME_OK = 0,
    PW_FRAME_ERR_ARGUMENT = -1,
    PW_FRAME_ERR_RANGE = -2
} pw_frame_status_t;

typedef struct {
    uint32_t seq;
    uint32_t uptime_ms;     /* monotonic milliseconds since boot */
    uint64_t ts_ms;         /* wall-clock milliseconds; 0 while time is invalid */
    uint8_t time_valid;     /* 0 without SNTP/RTC, 1 only with valid ts_ms */

    pw_field_meta_t temp_meta;
    float temp_c;

    pw_field_meta_t humidity_meta;
    float humidity_pct;

    pw_field_meta_t light_meta;
    float light_lux;

    pw_field_meta_t pir_meta;
    pw_pir_state_t pir_state; /* human/heat motion only, not cat presence */

    pw_field_meta_t mq2_adc_meta;
    uint32_t mq2_adc_mv;      /* ADC voltage only; never a PPM value */

    pw_field_meta_t food_meta;
    float food_g;             /* simulated weight with source SIMULATED */

    pw_field_meta_t water_meta;
    float water_g;            /* simulated weight with source SIMULATED */

    pw_field_meta_t beep_meta;
    uint8_t beep_off;         /* 1 when buzzer is known to be OFF */
} pw_sensor_frame_t;

/* Initialise metadata/values; ts_ms stays 0 and time_valid stays 0. */
void pw_sensor_frame_init(pw_sensor_frame_t *frame, uint32_t seq, uint32_t uptime_ms);

/* Invalidate and clear all measurement fields, keeping seq/time header. */
void pw_sensor_frame_clear_measurements(pw_sensor_frame_t *frame);

/* Set wall-clock time; invalid time is forced to ts_ms=0, time_valid=0. */
pw_frame_status_t pw_sensor_frame_set_time(pw_sensor_frame_t *frame,
                                           uint64_t ts_ms, uint8_t time_valid);

pw_frame_status_t pw_sensor_frame_set_temperature(pw_sensor_frame_t *frame,
                                                  float temp_c, int status,
                                                  pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_humidity(pw_sensor_frame_t *frame,
                                               float humidity_pct, int status,
                                               pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_light(pw_sensor_frame_t *frame,
                                            float light_lux, int status,
                                            pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_pir(pw_sensor_frame_t *frame,
                                          pw_pir_state_t state, int status,
                                          pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_mq2_adc(pw_sensor_frame_t *frame,
                                              uint32_t adc_mv, int status,
                                              pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_food_weight(pw_sensor_frame_t *frame,
                                                  float food_g, int status,
                                                  pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_water_weight(pw_sensor_frame_t *frame,
                                                   float water_g, int status,
                                                   pw_data_source_t source);
pw_frame_status_t pw_sensor_frame_set_beep_off(pw_sensor_frame_t *frame,
                                               uint8_t beep_off, int status,
                                               pw_data_source_t source);

#endif /* SENSOR_FRAME_H */
