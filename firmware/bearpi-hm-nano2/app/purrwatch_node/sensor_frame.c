#include <stddef.h>
#include <string.h>

#include "sensor_frame.h"

#define PW_FRAME_FLOAT_LIMIT 1.0e30f

static uint8_t IsFiniteFloat(float value)
{
    return (value == value && value <= PW_FRAME_FLOAT_LIMIT &&
            value >= -PW_FRAME_FLOAT_LIMIT) ? 1U : 0U;
}

static void ResetMeta(pw_field_meta_t *meta)
{
    meta->valid = 0U;
    meta->source = PW_SOURCE_NONE;
    meta->status = PW_FRAME_STATUS_UNSET;
}

static void ClearField(pw_field_meta_t *meta, float *value)
{
    ResetMeta(meta);
    *value = 0.0f;
}

static pw_frame_status_t SetFloatField(pw_field_meta_t *meta, float *value,
                                       float new_value, int status,
                                       pw_data_source_t source)
{
    if (meta == NULL || value == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    meta->status = status;
    meta->source = source;
    if (status != 0) {
        meta->valid = 0U;
        *value = 0.0f;
        return PW_FRAME_OK;
    }
    if (source == PW_SOURCE_NONE) {
        meta->valid = 0U;
        meta->status = PW_FRAME_ERR_ARGUMENT;
        *value = 0.0f;
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (!IsFiniteFloat(new_value)) {
        meta->valid = 0U;
        meta->status = PW_FRAME_ERR_RANGE;
        *value = 0.0f;
        return PW_FRAME_ERR_RANGE;
    }
    meta->valid = 1U;
    *value = new_value;
    return PW_FRAME_OK;
}

void pw_sensor_frame_init(pw_sensor_frame_t *frame, uint32_t seq, uint32_t uptime_ms)
{
    if (frame == NULL) {
        return;
    }
    memset(frame, 0, sizeof(*frame));
    frame->seq = seq;
    frame->uptime_ms = uptime_ms;
    frame->ts_ms = 0U;
    frame->time_valid = 0U;

    ResetMeta(&frame->temp_meta);
    ResetMeta(&frame->humidity_meta);
    ResetMeta(&frame->light_meta);
    ResetMeta(&frame->pir_meta);
    ResetMeta(&frame->mq2_adc_meta);
    ResetMeta(&frame->food_meta);
    ResetMeta(&frame->water_meta);
    ResetMeta(&frame->beep_meta);
    frame->pir_state = PW_PIR_STATE_UNKNOWN;
}

void pw_sensor_frame_clear_measurements(pw_sensor_frame_t *frame)
{
    if (frame == NULL) {
        return;
    }
    ClearField(&frame->temp_meta, &frame->temp_c);
    ClearField(&frame->humidity_meta, &frame->humidity_pct);
    ClearField(&frame->light_meta, &frame->light_lux);
    ResetMeta(&frame->pir_meta);
    frame->pir_state = PW_PIR_STATE_UNKNOWN;
    frame->mq2_adc_meta.valid = 0U;
    frame->mq2_adc_meta.source = PW_SOURCE_NONE;
    frame->mq2_adc_meta.status = PW_FRAME_STATUS_UNSET;
    frame->mq2_adc_mv = 0U;
    ClearField(&frame->food_meta, &frame->food_g);
    ClearField(&frame->water_meta, &frame->water_g);
    frame->beep_meta.valid = 0U;
    frame->beep_meta.source = PW_SOURCE_NONE;
    frame->beep_meta.status = PW_FRAME_STATUS_UNSET;
    frame->beep_off = 0U;
}

pw_frame_status_t pw_sensor_frame_set_time(pw_sensor_frame_t *frame,
                                           uint64_t ts_ms, uint8_t time_valid)
{
    if (frame == NULL || time_valid > 1U) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (time_valid != 0U) {
        if (ts_ms == 0U) {
            return PW_FRAME_ERR_ARGUMENT;
        }
        frame->ts_ms = ts_ms;
        frame->time_valid = 1U;
    } else {
        frame->ts_ms = 0U;
        frame->time_valid = 0U;
    }
    return PW_FRAME_OK;
}

pw_frame_status_t pw_sensor_frame_set_temperature(pw_sensor_frame_t *frame,
                                                  float temp_c, int status,
                                                  pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    return SetFloatField(&frame->temp_meta, &frame->temp_c, temp_c, status, source);
}

pw_frame_status_t pw_sensor_frame_set_humidity(pw_sensor_frame_t *frame,
                                               float humidity_pct, int status,
                                               pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    return SetFloatField(&frame->humidity_meta, &frame->humidity_pct,
                         humidity_pct, status, source);
}

pw_frame_status_t pw_sensor_frame_set_light(pw_sensor_frame_t *frame,
                                            float light_lux, int status,
                                            pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    return SetFloatField(&frame->light_meta, &frame->light_lux, light_lux,
                         status, source);
}

pw_frame_status_t pw_sensor_frame_set_pir(pw_sensor_frame_t *frame,
                                          pw_pir_state_t state, int status,
                                          pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    frame->pir_meta.status = status;
    frame->pir_meta.source = source;
    if (status != 0) {
        frame->pir_meta.valid = 0U;
        frame->pir_state = PW_PIR_STATE_ERROR;
        return PW_FRAME_OK;
    }
    if (source == PW_SOURCE_NONE) {
        frame->pir_meta.valid = 0U;
        frame->pir_meta.status = PW_FRAME_ERR_ARGUMENT;
        frame->pir_state = PW_PIR_STATE_ERROR;
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (state != PW_PIR_STATE_IDLE && state != PW_PIR_STATE_MOTION) {
        frame->pir_meta.valid = 0U;
        frame->pir_meta.status = PW_FRAME_ERR_RANGE;
        frame->pir_state = PW_PIR_STATE_ERROR;
        return PW_FRAME_ERR_RANGE;
    }
    frame->pir_meta.valid = 1U;
    frame->pir_state = state;
    return PW_FRAME_OK;
}

pw_frame_status_t pw_sensor_frame_set_mq2_adc(pw_sensor_frame_t *frame,
                                              uint32_t adc_mv, int status,
                                              pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    frame->mq2_adc_meta.status = status;
    frame->mq2_adc_meta.source = source;
    if (status != 0) {
        frame->mq2_adc_meta.valid = 0U;
        frame->mq2_adc_mv = 0U;
        return PW_FRAME_OK;
    }
    if (source == PW_SOURCE_NONE) {
        frame->mq2_adc_meta.valid = 0U;
        frame->mq2_adc_meta.status = PW_FRAME_ERR_ARGUMENT;
        frame->mq2_adc_mv = 0U;
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (adc_mv > PW_MQ2_ADC_MAX_MV) {
        frame->mq2_adc_meta.valid = 0U;
        frame->mq2_adc_meta.status = PW_FRAME_ERR_RANGE;
        frame->mq2_adc_mv = 0U;
        return PW_FRAME_ERR_RANGE;
    }
    frame->mq2_adc_meta.valid = 1U;
    frame->mq2_adc_mv = adc_mv;
    return PW_FRAME_OK;
}

pw_frame_status_t pw_sensor_frame_set_food_weight(pw_sensor_frame_t *frame,
                                                  float food_g, int status,
                                                  pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (status == 0 && (!IsFiniteFloat(food_g) || food_g < 0.0f)) {
        frame->food_meta.valid = 0U;
        frame->food_meta.source = source;
        frame->food_meta.status = PW_FRAME_ERR_RANGE;
        frame->food_g = 0.0f;
        return PW_FRAME_ERR_RANGE;
    }
    return SetFloatField(&frame->food_meta, &frame->food_g, food_g, status, source);
}

pw_frame_status_t pw_sensor_frame_set_water_weight(pw_sensor_frame_t *frame,
                                                   float water_g, int status,
                                                   pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (status == 0 && (!IsFiniteFloat(water_g) || water_g < 0.0f)) {
        frame->water_meta.valid = 0U;
        frame->water_meta.source = source;
        frame->water_meta.status = PW_FRAME_ERR_RANGE;
        frame->water_g = 0.0f;
        return PW_FRAME_ERR_RANGE;
    }
    return SetFloatField(&frame->water_meta, &frame->water_g, water_g, status, source);
}

pw_frame_status_t pw_sensor_frame_set_beep_off(pw_sensor_frame_t *frame,
                                               uint8_t beep_off, int status,
                                               pw_data_source_t source)
{
    if (frame == NULL) {
        return PW_FRAME_ERR_ARGUMENT;
    }
    frame->beep_meta.status = status;
    frame->beep_meta.source = source;
    if (status != 0) {
        frame->beep_meta.valid = 0U;
        frame->beep_off = 0U;
        return PW_FRAME_OK;
    }
    if (source == PW_SOURCE_NONE) {
        frame->beep_meta.valid = 0U;
        frame->beep_meta.status = PW_FRAME_ERR_ARGUMENT;
        frame->beep_off = 0U;
        return PW_FRAME_ERR_ARGUMENT;
    }
    if (beep_off > 1U) {
        frame->beep_meta.valid = 0U;
        frame->beep_meta.status = PW_FRAME_ERR_RANGE;
        frame->beep_off = 0U;
        return PW_FRAME_ERR_RANGE;
    }
    frame->beep_meta.valid = 1U;
    frame->beep_off = beep_off;
    return PW_FRAME_OK;
}
