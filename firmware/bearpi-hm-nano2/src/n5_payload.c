#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "n5_payload.h"

#define N5_PAYLOAD_FLOAT_LIMIT 1.0e30f

typedef struct {
    char *buf;
    size_t cap;
    size_t len;
    size_t required;
    int overflow;
} n5_writer_t;

static uint8_t IsFiniteFloat(float value)
{
    return (value == value && value <= N5_PAYLOAD_FLOAT_LIMIT &&
            value >= -N5_PAYLOAD_FLOAT_LIMIT) ? 1U : 0U;
}

static size_t BoundedStringLen(const char *s, size_t max_len)
{
    size_t i;

    for (i = 0U; i < max_len; i++) {
        if (s[i] == '\0') {
            break;
        }
    }
    return i;
}

static int IsValidNodeId(const char *node_id)
{
    size_t i;
    size_t len;

    if (node_id == NULL) {
        return 0;
    }
    len = BoundedStringLen(node_id, N5_PAYLOAD_NODE_ID_MAX + 1U);
    if (len == 0U || len > N5_PAYLOAD_NODE_ID_MAX) {
        return 0;
    }
    for (i = 0U; i < len; i++) {
        char c = node_id[i];
        int alpha = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
        int digit = (c >= '0' && c <= '9');
        if (!alpha && !digit && c != '_' && c != '-') {
            return 0;
        }
    }
    return 1;
}

static int IsValidSamplingMode(const char *mode)
{
    size_t len;

    if (mode == NULL) {
        return 0;
    }
    len = BoundedStringLen(mode, N5_PAYLOAD_SAMPLING_MODE_MAX);
    if (len == 0U || len >= N5_PAYLOAD_SAMPLING_MODE_MAX) {
        return 0;
    }
    if (len == 6U && memcmp(mode, "normal", 6U) == 0) {
        return 1;
    }
    if (len == 5U && memcmp(mode, "focus", 5U) == 0) {
        return 1;
    }
    return 0;
}

static void WriterInit(n5_writer_t *w, char *buf, size_t cap)
{
    w->buf = buf;
    w->cap = cap;
    w->len = 0U;
    w->required = 0U;
    w->overflow = 0;
    if (buf != NULL && cap > 0U) {
        buf[0] = '\0';
    }
}

static void WriterWrite(n5_writer_t *w, const char *data, size_t len)
{
    w->required += len;
    if (w->overflow) {
        return;
    }
    if (len >= w->cap - w->len) {
        w->overflow = 1;
        return;
    }
    memcpy(&w->buf[w->len], data, len);
    w->len += len;
    w->buf[w->len] = '\0';
}

static void WriterWriteLiteral(n5_writer_t *w, const char *text)
{
    WriterWrite(w, text, strlen(text));
}

static void WriterWriteFormat(n5_writer_t *w, const char *fmt, ...)
{
    char temp[64];
    va_list args;
    int written;

    va_start(args, fmt);
    written = vsnprintf(temp, sizeof(temp), fmt, args);
    va_end(args);
    if (written < 0 || (size_t)written >= sizeof(temp)) {
        w->overflow = 1;
        return;
    }
    WriterWrite(w, temp, (size_t)written);
}

static void SetEmptyBuffer(char *buf, size_t buf_len)
{
    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
}

n5_payload_status_t n5_payload_from_frame(const pw_sensor_frame_t *frame,
                                          const char *node_id,
                                          const char *sampling_mode,
                                          n5_payload_t *out)
{
    const char *mode;
    size_t node_len;
    size_t mode_len;

    if (out != NULL) {
        memset(out, 0, sizeof(*out));
    }
    if (frame == NULL || node_id == NULL || out == NULL) {
        return N5_PAYLOAD_ERR_ARGUMENT;
    }
    if (!IsValidNodeId(node_id)) {
        return N5_PAYLOAD_ERR_ARGUMENT;
    }
    mode = (sampling_mode != NULL) ? sampling_mode : "normal";
    if (!IsValidSamplingMode(mode)) {
        return N5_PAYLOAD_ERR_ARGUMENT;
    }

    node_len = strlen(node_id);
    mode_len = strlen(mode);
    memcpy(out->node_id, node_id, node_len + 1U);
    memcpy(out->sampling_mode, mode, mode_len + 1U);

    /* Never invent a Unix time without a valid wall-clock flag. */
    if (frame->time_valid == 1U && frame->ts_ms != 0U) {
        out->has_ts_ms = 1U;
        out->ts_ms = frame->ts_ms;
    }

    /* Only validated HARDWARE fields from the unified frame are mapped. */
    if (frame->temp_meta.valid == 1U && frame->temp_meta.source == PW_SOURCE_HARDWARE &&
        IsFiniteFloat(frame->temp_c)) {
        out->has_temp_c = 1U;
        out->temp_c = frame->temp_c;
    }
    if (frame->humidity_meta.valid == 1U && frame->humidity_meta.source == PW_SOURCE_HARDWARE &&
        IsFiniteFloat(frame->humidity_pct)) {
        out->has_humidity_pct = 1U;
        out->humidity_pct = frame->humidity_pct;
    }
    if (frame->light_meta.valid == 1U && frame->light_meta.source == PW_SOURCE_HARDWARE &&
        IsFiniteFloat(frame->light_lux)) {
        out->has_light_lux = 1U;
        out->light_lux = frame->light_lux;
    }
    if (frame->pir_meta.valid == 1U && frame->pir_meta.source == PW_SOURCE_HARDWARE &&
        (frame->pir_state == PW_PIR_STATE_IDLE || frame->pir_state == PW_PIR_STATE_MOTION)) {
        out->has_pir_motion = 1U;
        out->pir_motion = (frame->pir_state == PW_PIR_STATE_MOTION) ? 1U : 0U;
    }
    if (frame->mq2_adc_meta.valid == 1U && frame->mq2_adc_meta.source == PW_SOURCE_HARDWARE &&
        frame->mq2_adc_mv <= PW_MQ2_ADC_MAX_MV) {
        out->has_mq2_adc_mv = 1U;
        out->mq2_adc_mv = frame->mq2_adc_mv;
    }

    /*
     * Deliberately ignored:
     *   - food_meta/food_g and water_meta/water_g: SIMULATED in N4, emitted as
     *     JSON null only;
     *   - beep_meta/beep_off: no backend telemetry field;
     *   - seq/uptime_ms: not part of the backend telemetry contract.
     */
    return N5_PAYLOAD_OK;
}

n5_payload_status_t n5_payload_to_json(const n5_payload_t *payload,
                                       char *buf, size_t buf_len,
                                       size_t *out_len)
{
    n5_writer_t w;

    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
    if (out_len != NULL) {
        *out_len = 0U;
    }
    if (payload == NULL || buf == NULL || buf_len == 0U) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_ARGUMENT;
    }
    if (!IsValidNodeId(payload->node_id) || !IsValidSamplingMode(payload->sampling_mode)) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_ARGUMENT;
    }
    if (payload->has_ts_ms && payload->ts_ms == 0U) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_RANGE;
    }
    if ((payload->has_temp_c && !IsFiniteFloat(payload->temp_c)) ||
        (payload->has_humidity_pct && !IsFiniteFloat(payload->humidity_pct)) ||
        (payload->has_light_lux && !IsFiniteFloat(payload->light_lux))) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_RANGE;
    }
    if (payload->has_pir_motion && payload->pir_motion > 1U) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_RANGE;
    }
    if (payload->has_mq2_adc_mv && payload->mq2_adc_mv > PW_MQ2_ADC_MAX_MV) {
        SetEmptyBuffer(buf, buf_len);
        return N5_PAYLOAD_ERR_RANGE;
    }

    WriterInit(&w, buf, buf_len);
    WriterWriteLiteral(&w, "{\"node_id\":\"");
    WriterWriteLiteral(&w, payload->node_id);
    WriterWriteLiteral(&w, "\"");

    if (payload->has_ts_ms) {
        WriterWriteFormat(&w, ",\"ts_ms\":%llu", (unsigned long long)payload->ts_ms);
    }
    if (payload->has_temp_c) {
        WriterWriteFormat(&w, ",\"temp_c\":%.2f", (double)payload->temp_c);
    }
    if (payload->has_humidity_pct) {
        WriterWriteFormat(&w, ",\"humidity\":%.2f", (double)payload->humidity_pct);
    }
    if (payload->has_light_lux) {
        WriterWriteFormat(&w, ",\"illuminance\":%.1f", (double)payload->light_lux);
    }
    if (payload->has_pir_motion) {
        WriterWriteLiteral(&w, payload->pir_motion ? ",\"pir_motion\":true" : ",\"pir_motion\":false");
    }
    if (payload->has_mq2_adc_mv) {
        WriterWriteFormat(&w, ",\"smoke_mv\":%lu", (unsigned long)payload->mq2_adc_mv);
    }

    /* FOOD/WATER remain explicit nulls; never treat SIMULATED values as real. */
    WriterWriteLiteral(&w, ",\"food_g\":null,\"water_g\":null");
    WriterWriteLiteral(&w, ",\"sampling_mode\":\"");
    WriterWriteLiteral(&w, payload->sampling_mode);
    WriterWriteLiteral(&w, "\"}");

    if (w.overflow) {
        SetEmptyBuffer(buf, buf_len);
        if (out_len != NULL) {
            *out_len = w.required;
        }
        return N5_PAYLOAD_ERR_BUFFER;
    }
    if (out_len != NULL) {
        *out_len = w.len;
    }
    return N5_PAYLOAD_OK;
}

n5_payload_status_t n5_payload_build_json(const pw_sensor_frame_t *frame,
                                          const char *node_id,
                                          const char *sampling_mode,
                                          char *buf, size_t buf_len,
                                          size_t *out_len)
{
    n5_payload_t payload;
    n5_payload_status_t status;

    if (buf != NULL && buf_len > 0U) {
        buf[0] = '\0';
    }
    if (out_len != NULL) {
        *out_len = 0U;
    }
    status = n5_payload_from_frame(frame, node_id, sampling_mode, &payload);
    if (status != N5_PAYLOAD_OK) {
        return status;
    }
    return n5_payload_to_json(&payload, buf, buf_len, out_len);
}

const char *n5_payload_status_name(n5_payload_status_t status)
{
    switch (status) {
        case N5_PAYLOAD_OK:
            return "OK";
        case N5_PAYLOAD_ERR_ARGUMENT:
            return "ARGUMENT";
        case N5_PAYLOAD_ERR_RANGE:
            return "RANGE";
        case N5_PAYLOAD_ERR_BUFFER:
            return "BUFFER";
        default:
            return "UNKNOWN";
    }
}
