/*
 * Host-only logic tests for N5-B n5_payload and n5_ring modules.
 * No board SDK, Wi-Fi, MQTT, SNTP, GPIO, I2C, ADC or PWM dependency.
 * Compile without any N4_BOARD_* macro to verify payload mapping is
 * board-agnostic.
 */
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "n5_payload.h"
#include "n5_ring.h"

static int g_checks = 0;
static int g_failures = 0;

#define CHECK_TRUE(cond, msg) do { \
    g_checks++; \
    if (!(cond)) { \
        g_failures++; \
        printf("FAIL: %s (line %d)\n", msg, __LINE__); \
    } \
} while (0)

#define CHECK_EQ_INT(actual, expected, msg) do { \
    long long a_ = (long long)(actual); \
    long long e_ = (long long)(expected); \
    g_checks++; \
    if (a_ != e_) { \
        g_failures++; \
        printf("FAIL: %s (line %d): got %.0f expected %.0f\n", msg, __LINE__, \
               (double)a_, (double)e_); \
    } \
} while (0)

#define CHECK_STR_EQ(actual, expected, msg) do { \
    const char *a_ = (actual); \
    const char *e_ = (expected); \
    g_checks++; \
    if (a_ == NULL || e_ == NULL || strcmp(a_, e_) != 0) { \
        g_failures++; \
        printf("FAIL: %s (line %d): got [%s] expected [%s]\n", msg, __LINE__, \
               a_ ? a_ : "(null)", e_ ? e_ : "(null)"); \
    } \
} while (0)

#define CHECK_STR_CONTAINS(haystack, needle, msg) do { \
    const char *h_ = (haystack); \
    const char *n_ = (needle); \
    g_checks++; \
    if (h_ == NULL || n_ == NULL || strstr(h_, n_) == NULL) { \
        g_failures++; \
        printf("FAIL: %s (line %d): missing [%s] in [%s]\n", msg, __LINE__, \
               n_ ? n_ : "(null)", h_ ? h_ : "(null)"); \
    } \
} while (0)

#define CHECK_STR_NOT_CONTAINS(haystack, needle, msg) do { \
    const char *h_ = (haystack); \
    const char *n_ = (needle); \
    g_checks++; \
    if (h_ != NULL && n_ != NULL && strstr(h_, n_) != NULL) { \
        g_failures++; \
        printf("FAIL: %s (line %d): unexpected [%s] in [%s]\n", msg, __LINE__, \
               n_ ? n_ : "(null)", h_ ? h_ : "(null)"); \
    } \
} while (0)

static int FloatNear(float actual, float expected, float epsilon)
{
    float diff = actual - expected;

    if (diff < 0.0f) {
        diff = -diff;
    }
    return diff <= epsilon;
}

#define CHECK_NEAR(actual, expected, eps, msg) do { \
    g_checks++; \
    if (!FloatNear((actual), (expected), (eps))) { \
        g_failures++; \
        printf("FAIL: %s (line %d): got %.4f expected %.4f\n", msg, __LINE__, \
               (double)(actual), (double)(expected)); \
    } \
} while (0)

static void MakeFrame(pw_sensor_frame_t *frame, uint32_t seq)
{
    float temp = (float)(seq % 97U) + 0.5f;

    pw_sensor_frame_init(frame, seq, seq * 1000U);
    (void)pw_sensor_frame_set_temperature(frame, temp, 0, PW_SOURCE_HARDWARE);
    frame->temp_c = temp;
}

/* ------------------------------------------------------------------------- */
/* Payload tests                                                             */
/* ------------------------------------------------------------------------- */

static void TestPayloadIa1(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    char json2[512];
    size_t len = 0U;
    size_t len2 = 0U;
    const char *expected =
        "{\"node_id\":\"env-01\",\"temp_c\":24.50,\"humidity\":56.50,"
        "\"illuminance\":320.5,\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"normal\"}";

    pw_sensor_frame_init(&frame, 11U, 11000U);
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 24.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set temp");
    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 56.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set humidity");
    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 320.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set light");

    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", &payload),
                 N5_PAYLOAD_OK, "IA1 payload map");
    CHECK_STR_EQ(payload.node_id, "env-01", "IA1 payload node id");
    CHECK_STR_EQ(payload.sampling_mode, "normal", "IA1 payload mode");
    CHECK_EQ_INT(payload.has_ts_ms, 0, "IA1 no ts_ms without time_valid");
    CHECK_EQ_INT(payload.has_temp_c, 1, "IA1 has temp");
    CHECK_EQ_INT(payload.has_humidity_pct, 1, "IA1 has humidity");
    CHECK_EQ_INT(payload.has_light_lux, 1, "IA1 has light");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "IA1 has no PIR");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "IA1 has no MQ-2");
    CHECK_NEAR(payload.temp_c, 24.5f, 0.001f, "IA1 temp value");
    CHECK_NEAR(payload.humidity_pct, 56.5f, 0.001f, "IA1 humidity value");
    CHECK_NEAR(payload.light_lux, 320.5f, 0.001f, "IA1 light value");

    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "IA1 to_json");
    CHECK_STR_EQ(json, expected, "IA1 exact JSON");
    CHECK_EQ_INT(len, strlen(expected), "IA1 JSON length");
    CHECK_STR_CONTAINS(json, "\"food_g\":null", "IA1 food null");
    CHECK_STR_CONTAINS(json, "\"water_g\":null", "IA1 water null");
    CHECK_STR_NOT_CONTAINS(json, "pir_motion", "IA1 no PIR field");
    CHECK_STR_NOT_CONTAINS(json, "smoke_mv", "IA1 no MQ-2 field");
    CHECK_STR_NOT_CONTAINS(json, "smoke_alarm", "IA1 no smoke_alarm");
    CHECK_STR_NOT_CONTAINS(json, "ppm", "IA1 no ppm");
    CHECK_STR_NOT_CONTAINS(json, "beep", "IA1 no beep field");
    CHECK_STR_NOT_CONTAINS(json, "ts_ms", "IA1 no fake timestamp");
    CHECK_STR_NOT_CONTAINS(json, "\"seq\"", "IA1 no seq field");
    CHECK_STR_NOT_CONTAINS(json, "uptime_ms", "IA1 no uptime field");

    CHECK_EQ_INT(n5_payload_build_json(&frame, "env-01", NULL, json2, sizeof(json2), &len2),
                 N5_PAYLOAD_OK, "IA1 convenience build with NULL mode defaults normal");
    CHECK_STR_EQ(json2, expected, "IA1 convenience JSON");
    CHECK_EQ_INT(len2, len, "IA1 convenience length");
}

static void TestPayloadIs1(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    size_t len = 0U;
    const char *motion_expected =
        "{\"node_id\":\"pir-01\",\"pir_motion\":true,\"food_g\":null,"
        "\"water_g\":null,\"sampling_mode\":\"normal\"}";
    const char *idle_expected =
        "{\"node_id\":\"pir-01\",\"pir_motion\":false,\"food_g\":null,"
        "\"water_g\":null,\"sampling_mode\":\"normal\"}";
    const char *empty_expected =
        "{\"node_id\":\"pir-01\",\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"normal\"}";

    pw_sensor_frame_init(&frame, 21U, 21000U);
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_MOTION, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IS1 set PIR motion");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "pir-01", "normal", &payload),
                 N5_PAYLOAD_OK, "IS1 motion payload map");
    CHECK_EQ_INT(payload.has_pir_motion, 1, "IS1 motion present");
    CHECK_EQ_INT(payload.pir_motion, 1, "IS1 motion true");
    CHECK_EQ_INT(payload.has_temp_c, 0, "IS1 no temp");
    CHECK_EQ_INT(payload.has_humidity_pct, 0, "IS1 no humidity");
    CHECK_EQ_INT(payload.has_light_lux, 0, "IS1 no light");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "IS1 no MQ-2");
    CHECK_STR_NOT_CONTAINS(payload.node_id, "cat", "IS1 node id has no cat wording");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "IS1 motion to_json");
    CHECK_STR_EQ(json, motion_expected, "IS1 motion exact JSON");
    CHECK_STR_NOT_CONTAINS(json, "cat", "IS1 PIR not described as cat presence");
    CHECK_STR_NOT_CONTAINS(json, "smoke", "IS1 no smoke fields");
    CHECK_STR_NOT_CONTAINS(json, "temp", "IS1 no temp fields");

    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_IDLE, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IS1 set PIR idle");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "pir-01", "normal", &payload),
                 N5_PAYLOAD_OK, "IS1 idle payload map");
    CHECK_EQ_INT(payload.has_pir_motion, 1, "IS1 idle present");
    CHECK_EQ_INT(payload.pir_motion, 0, "IS1 idle false");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "IS1 idle to_json");
    CHECK_STR_EQ(json, idle_expected, "IS1 idle exact JSON");

    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_IDLE, -3, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IS1 record PIR failure");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "pir-01", "normal", &payload),
                 N5_PAYLOAD_OK, "IS1 invalid PIR payload map");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "IS1 invalid PIR not sent");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "IS1 invalid PIR to_json");
    CHECK_STR_EQ(json, empty_expected, "IS1 invalid PIR omits pir_motion");
}

static void TestPayloadSf1(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    size_t len = 0U;
    const char *expected =
        "{\"node_id\":\"smoke-01\",\"smoke_mv\":87,\"food_g\":null,"
        "\"water_g\":null,\"sampling_mode\":\"normal\"}";
    const char *empty_expected =
        "{\"node_id\":\"smoke-01\",\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"normal\"}";

    pw_sensor_frame_init(&frame, 31U, 31000U);
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "SF1 set MQ2 87mV");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "smoke-01", "normal", &payload),
                 N5_PAYLOAD_OK, "SF1 payload map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 1, "SF1 MQ2 present");
    CHECK_EQ_INT(payload.mq2_adc_mv, 87, "SF1 MQ2 raw mV");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "SF1 no PIR");
    CHECK_EQ_INT(payload.has_temp_c, 0, "SF1 no temp");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "SF1 to_json");
    CHECK_STR_EQ(json, expected, "SF1 exact JSON");
    CHECK_STR_NOT_CONTAINS(json, "smoke_alarm", "SF1 never emits smoke_alarm");
    CHECK_STR_NOT_CONTAINS(json, "ppm", "SF1 never emits ppm");
    CHECK_STR_NOT_CONTAINS(json, "alarm", "SF1 no alarm conclusion");
    CHECK_STR_NOT_CONTAINS(json, "smoke_mv_ppm", "SF1 no converted ppm");
    CHECK_STR_NOT_CONTAINS(json, "beep", "SF1 no beep command/field");

    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, -2, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "SF1 record MQ2 failure");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "smoke-01", "normal", &payload),
                 N5_PAYLOAD_OK, "SF1 invalid MQ2 payload map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "SF1 invalid MQ2 omitted");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "SF1 invalid MQ2 to_json");
    CHECK_STR_EQ(json, empty_expected, "SF1 invalid MQ2 JSON");
}

static void TestPayloadInvalidSimulatedAndLimits(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    size_t len = 0U;
    const char *base_expected =
        "{\"node_id\":\"env-01\",\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"normal\"}";

    /* Failed fields, simulated fields, and unconnected fields are all omitted. */
    pw_sensor_frame_init(&frame, 41U, 41000U);
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 30.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "invalid test temp valid first");
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 99.0f, -17, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "invalid test temp failure");
    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 50.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "invalid test simulated humidity");
    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 12.0f, 0, PW_SOURCE_NONE),
                 PW_FRAME_ERR_ARGUMENT, "light source NONE rejected by frame");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_MOTION, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "invalid test simulated PIR");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 3601U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_RANGE, "MQ2 over 3600mV rejected by frame");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, -2, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "invalid test MQ2 failure");
    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, 123.5f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "invalid test simulated food");
    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 456.5f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "invalid test simulated water");

    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", NULL, &payload),
                 N5_PAYLOAD_OK, "invalid/simulated payload map");
    CHECK_EQ_INT(payload.has_temp_c, 0, "failed temp omitted");
    CHECK_EQ_INT(payload.has_humidity_pct, 0, "simulated humidity omitted");
    CHECK_EQ_INT(payload.has_light_lux, 0, "unconnected light omitted");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "simulated PIR omitted");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "failed MQ2 omitted");
    CHECK_EQ_INT(payload.has_ts_ms, 0, "no ts_ms");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "invalid/simulated to_json");
    CHECK_STR_EQ(json, base_expected, "invalid/simulated exact JSON");
    CHECK_STR_NOT_CONTAINS(json, "123.5", "simulated food value not sent");
    CHECK_STR_NOT_CONTAINS(json, "456.5", "simulated water value not sent");
    CHECK_STR_NOT_CONTAINS(json, "temp_c", "failed temp not sent");
    CHECK_STR_NOT_CONTAINS(json, "humidity", "simulated humidity not sent");
    CHECK_STR_NOT_CONTAINS(json, "illuminance", "unconnected light not sent");
    CHECK_STR_NOT_CONTAINS(json, "pir_motion", "simulated PIR not sent");
    CHECK_STR_NOT_CONTAINS(json, "smoke_mv", "failed MQ2 not sent");

    /* Even if frame metadata says HARDWARE, N5-B never emits FOOD/WATER values. */
    pw_sensor_frame_init(&frame, 42U, 42000U);
    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, 99.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "craft hardware food weight");
    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 199.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "craft hardware water weight");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", &payload),
                 N5_PAYLOAD_OK, "food/water always null payload map");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "food/water always null to_json");
    CHECK_STR_EQ(json, base_expected, "food/water never serialized as values");
    CHECK_STR_NOT_CONTAINS(json, "99.5", "hardware food value not emitted");
    CHECK_STR_NOT_CONTAINS(json, "199.5", "hardware water value not emitted");

    /* Defensive frame metadata: valid HARDWARE with out-of-range MQ2 is skipped. */
    pw_sensor_frame_init(&frame, 43U, 43000U);
    frame.mq2_adc_meta.valid = 1U;
    frame.mq2_adc_meta.source = PW_SOURCE_HARDWARE;
    frame.mq2_adc_meta.status = 0;
    frame.mq2_adc_mv = 4000U;
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "smoke-01", "normal", &payload),
                 N5_PAYLOAD_OK, "out-of-range crafted MQ2 map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "out-of-range MQ2 omitted");

    /* Max valid ADC value is accepted as raw mV. */
    pw_sensor_frame_init(&frame, 44U, 44000U);
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 3600U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "MQ2 max 3600mV accepted");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "smoke-01", "normal", &payload),
                 N5_PAYLOAD_OK, "MQ2 max payload map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 1, "MQ2 max present");
    CHECK_EQ_INT(payload.mq2_adc_mv, 3600, "MQ2 max raw mV");
}

static void TestPayloadTimeAndAllFields(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    size_t len = 0U;
    const char *base_expected =
        "{\"node_id\":\"env-01\",\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"normal\"}";
    const char *time_expected =
        "{\"node_id\":\"env-01\",\"ts_ms\":1798167783000,\"food_g\":null,"
        "\"water_g\":null,\"sampling_mode\":\"normal\"}";
    const char *all_expected =
        "{\"node_id\":\"all-01\",\"ts_ms\":1798167783000,\"temp_c\":25.00,"
        "\"humidity\":50.00,\"illuminance\":100.0,\"pir_motion\":true,"
        "\"smoke_mv\":120,\"food_g\":null,\"water_g\":null,"
        "\"sampling_mode\":\"focus\"}";

    /* time_valid=0 must not emit a forged timestamp even if ts_ms is dirty. */
    pw_sensor_frame_init(&frame, 51U, 51000U);
    frame.ts_ms = 1798167783000ULL;
    frame.time_valid = 0U;
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", &payload),
                 N5_PAYLOAD_OK, "invalid time payload map");
    CHECK_EQ_INT(payload.has_ts_ms, 0, "time_valid=0 omits ts_ms");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "invalid time to_json");
    CHECK_STR_EQ(json, base_expected, "time_valid=0 JSON has no ts_ms");
    CHECK_STR_NOT_CONTAINS(json, "ts_ms", "time_valid=0 no ts_ms key");

    /* Valid wall-clock time is emitted. */
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798167783000ULL, 1U),
                 PW_FRAME_OK, "set valid time");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", &payload),
                 N5_PAYLOAD_OK, "valid time payload map");
    CHECK_EQ_INT(payload.has_ts_ms, 1, "valid time included");
    CHECK_EQ_INT(payload.ts_ms, 1798167783000LL, "valid ts value");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "valid time to_json");
    CHECK_STR_EQ(json, time_expected, "valid time exact JSON");

    /* time_valid=1 with ts_ms=0 is defensive-invalid and must be omitted. */
    frame.time_valid = 1U;
    frame.ts_ms = 0U;
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", &payload),
                 N5_PAYLOAD_OK, "time_valid=1 ts=0 payload map");
    CHECK_EQ_INT(payload.has_ts_ms, 0, "ts_ms=0 omitted even if flag set");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "time_valid=1 ts=0 to_json");
    CHECK_STR_EQ(json, base_expected, "ts=0 JSON has no ts_ms");

    /* One frame with all hardware fields works without board macros. */
    pw_sensor_frame_init(&frame, 52U, 52000U);
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798167783000ULL, 1U),
                 PW_FRAME_OK, "ALL set time");
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 25.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "ALL set temp");
    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 50.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "ALL set humidity");
    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 100.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "ALL set light");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_MOTION, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "ALL set PIR");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 120U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "ALL set MQ2");
    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, 88.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "ALL set simulated food");
    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 188.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "ALL set simulated water");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "all-01", "focus", &payload),
                 N5_PAYLOAD_OK, "ALL payload map");
    CHECK_EQ_INT(payload.has_ts_ms, 1, "ALL has ts");
    CHECK_EQ_INT(payload.has_temp_c, 1, "ALL has temp");
    CHECK_EQ_INT(payload.has_humidity_pct, 1, "ALL has humidity");
    CHECK_EQ_INT(payload.has_light_lux, 1, "ALL has light");
    CHECK_EQ_INT(payload.has_pir_motion, 1, "ALL has PIR");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 1, "ALL has MQ2");
    CHECK_EQ_INT(payload.pir_motion, 1, "ALL PIR true");
    CHECK_EQ_INT(payload.mq2_adc_mv, 120, "ALL MQ2 mV");
    CHECK_STR_EQ(payload.sampling_mode, "focus", "ALL focus mode");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "ALL to_json");
    CHECK_STR_EQ(json, all_expected, "ALL exact JSON");
    CHECK_STR_NOT_CONTAINS(json, "88.0", "ALL simulated food not emitted");
    CHECK_STR_NOT_CONTAINS(json, "188.0", "ALL simulated water not emitted");
    CHECK_STR_NOT_CONTAINS(json, "smoke_alarm", "ALL no smoke_alarm");
    CHECK_STR_NOT_CONTAINS(json, "ppm", "ALL no ppm");
}

static void TestPayloadArgumentsAndBuffer(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    n5_payload_t bad;
    char json[512];
    char small[12];
    char exact[512];
    char long_id[70];
    char json2[512];
    size_t len = 0U;
    size_t required = 0U;
    size_t len2 = 0U;
    const char *mode_null = NULL;
    const char *mode_bad = "turbo";

    pw_sensor_frame_init(&frame, 61U, 61000U);
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 22.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "args set temp");

    CHECK_EQ_INT(n5_payload_from_frame(NULL, "env-01", "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "NULL frame rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, NULL, "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "NULL node id rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "", "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "empty node id rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "bad id", "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "node id with space rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "bad/id", "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "node id with slash rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "bad\"id", "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "node id with quote rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", mode_bad, &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "invalid sampling mode rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "Normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "case-sensitive sampling mode rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", "normal", NULL),
                 N5_PAYLOAD_ERR_ARGUMENT, "NULL payload out rejected");

    memset(long_id, 'a', sizeof(long_id));
    long_id[64] = '\0';
    CHECK_EQ_INT(n5_payload_from_frame(&frame, long_id, "normal", &payload),
                 N5_PAYLOAD_OK, "64-char node id accepted");
    CHECK_EQ_INT(n5_ring_capacity() >= 16U && n5_ring_capacity() <= 32U, 1,
                 "ring capacity in supported range");
    long_id[64] = 'a';
    long_id[65] = '\0';
    CHECK_EQ_INT(n5_payload_from_frame(&frame, long_id, "normal", &payload),
                 N5_PAYLOAD_ERR_ARGUMENT, "65-char node id rejected");

    CHECK_EQ_INT(n5_payload_from_frame(&frame, "env-01", mode_null, &payload),
                 N5_PAYLOAD_OK, "NULL sampling mode defaults normal");
    CHECK_STR_EQ(payload.sampling_mode, "normal", "default mode normal");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len),
                 N5_PAYLOAD_OK, "args build full JSON");

    /* to_json argument protection. */
    json2[0] = 'X';
    required = 123U;
    CHECK_EQ_INT(n5_payload_to_json(NULL, json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_ARGUMENT, "to_json NULL payload rejected");
    CHECK_EQ_INT(json2[0], '\0', "to_json clears buffer on error");
    CHECK_EQ_INT(required, 0, "to_json resets out_len on argument error");
    CHECK_EQ_INT(n5_payload_to_json(&payload, NULL, 10U, &required),
                 N5_PAYLOAD_ERR_ARGUMENT, "to_json NULL buffer rejected");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json2, 0U, &required),
                 N5_PAYLOAD_ERR_ARGUMENT, "to_json zero buffer length rejected");

    /* Buffer too small: cleared, reports required bytes excluding NUL. */
    small[0] = 'X';
    required = 0U;
    CHECK_EQ_INT(n5_payload_to_json(&payload, small, sizeof(small), &required),
                 N5_PAYLOAD_ERR_BUFFER, "small buffer returns ERR_BUFFER");
    CHECK_EQ_INT(small[0], '\0', "small buffer cleared on overflow");
    CHECK_EQ_INT(required, len, "required length excludes NUL");
    CHECK_EQ_INT(n5_payload_to_json(&payload, exact, required + 1U, &len2),
                 N5_PAYLOAD_OK, "exact required+1 buffer succeeds");
    CHECK_EQ_INT(len2, len, "exact buffer length matches");
    CHECK_STR_EQ(exact, json, "exact buffer content matches");

    /* Crafted invalid payload fields are rejected before serialization. */
    CHECK_EQ_INT(n5_payload_to_json(&payload, small, sizeof(small), NULL),
                 N5_PAYLOAD_ERR_BUFFER, "NULL out_len allowed on overflow");
    memset(&bad, 0, sizeof(bad));
    memcpy(bad.node_id, "env-01", 7U);
    memcpy(bad.sampling_mode, "normal", 7U);
    bad.has_ts_ms = 1U;
    bad.ts_ms = 0U;
    CHECK_EQ_INT(n5_payload_to_json(&bad, json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_RANGE, "crafted ts_ms=0 with flag rejected");
    memset(&bad, 0, sizeof(bad));
    memcpy(bad.node_id, "smoke-01", 9U);
    memcpy(bad.sampling_mode, "normal", 7U);
    bad.has_mq2_adc_mv = 1U;
    bad.mq2_adc_mv = 3601U;
    CHECK_EQ_INT(n5_payload_to_json(&bad, json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_RANGE, "crafted MQ2 over max rejected");
    memset(&bad, 0, sizeof(bad));
    memcpy(bad.node_id, "pir-01", 7U);
    memcpy(bad.sampling_mode, "normal", 7U);
    bad.has_pir_motion = 1U;
    bad.pir_motion = 2U;
    CHECK_EQ_INT(n5_payload_to_json(&bad, json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_RANGE, "crafted PIR > 1 rejected");
    memset(&bad, 0, sizeof(bad));
    memcpy(bad.node_id, "bad id", 7U);
    memcpy(bad.sampling_mode, "normal", 7U);
    CHECK_EQ_INT(n5_payload_to_json(&bad, json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_ARGUMENT, "crafted invalid node id rejected");

    CHECK_EQ_INT(n5_payload_build_json(NULL, "env-01", "normal", json2, sizeof(json2), &required),
                 N5_PAYLOAD_ERR_ARGUMENT, "build_json NULL frame rejected");
    CHECK_TRUE(strcmp(n5_payload_status_name(N5_PAYLOAD_OK), "OK") == 0, "status name OK");
    CHECK_TRUE(strcmp(n5_payload_status_name(N5_PAYLOAD_ERR_BUFFER), "BUFFER") == 0,
               "status name BUFFER");
    CHECK_TRUE(strcmp(n5_payload_status_name((n5_payload_status_t)99), "UNKNOWN") == 0,
               "status name UNKNOWN");
}

/* ------------------------------------------------------------------------- */
/* Ring buffer tests                                                         */
/* ------------------------------------------------------------------------- */

static void TestRingInitAndFifo(void)
{
    n5_ring_t ring;
    pw_sensor_frame_t frame;
    pw_sensor_frame_t out;
    uint32_t i;

    CHECK_EQ_INT(n5_ring_capacity(), N5_RING_CAPACITY, "ring capacity constant");
    CHECK_TRUE(N5_RING_CAPACITY >= 16U && N5_RING_CAPACITY <= 32U, "capacity 16..32");
    CHECK_EQ_INT(n5_ring_init(NULL), N5_RING_ERR_ARGUMENT, "init NULL rejected");

    memset(&ring, 0xA5, sizeof(ring));
    CHECK_EQ_INT(n5_ring_init(&ring), N5_RING_OK, "init OK");
    CHECK_TRUE(n5_ring_is_empty(&ring), "init empty");
    CHECK_TRUE(!n5_ring_is_full(&ring), "init not full");
    CHECK_EQ_INT(n5_ring_count(&ring), 0, "init count 0");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "init dropped 0");
    memset(&out, 0, sizeof(out));
    out.seq = 999U;
    CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_EMPTY, "empty pop returns EMPTY");
    CHECK_EQ_INT(out.seq, 999, "empty pop leaves out untouched");

    for (i = 1U; i <= 3U; i++) {
        MakeFrame(&frame, i);
        CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "fifo push OK");
    }
    CHECK_EQ_INT(n5_ring_count(&ring), 3, "fifo count 3");
    CHECK_TRUE(!n5_ring_is_empty(&ring), "fifo not empty");
    CHECK_TRUE(!n5_ring_is_full(&ring), "fifo not full");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "fifo no drops");

    for (i = 1U; i <= 3U; i++) {
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "fifo pop OK");
        CHECK_EQ_INT(out.seq, i, "fifo seq order");
        CHECK_EQ_INT(out.uptime_ms, i * 1000U, "fifo uptime copied");
        CHECK_NEAR(out.temp_c, (float)(i % 97U) + 0.5f, 0.001f, "fifo temp copied");
        CHECK_EQ_INT(n5_ring_count(&ring), 3U - i, "fifo count decrements");
    }
    CHECK_TRUE(n5_ring_is_empty(&ring), "fifo empty after drain");
    out.seq = 888U;
    CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_EMPTY, "drained pop returns EMPTY");
    CHECK_EQ_INT(out.seq, 888, "drained pop leaves out untouched");
}

static void TestRingFullAndDropNewest(void)
{
    n5_ring_t ring;
    pw_sensor_frame_t frame;
    pw_sensor_frame_t out;
    uint32_t i;
    uint32_t capacity = n5_ring_capacity();

    CHECK_EQ_INT(n5_ring_init(&ring), N5_RING_OK, "full test init");
    for (i = 1U; i <= capacity; i++) {
        MakeFrame(&frame, i);
        CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "fill push OK");
    }
    CHECK_TRUE(n5_ring_is_full(&ring), "queue full after capacity pushes");
    CHECK_TRUE(!n5_ring_is_empty(&ring), "full queue not empty");
    CHECK_EQ_INT(n5_ring_count(&ring), capacity, "full count == capacity");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "no drops before overflow");

    MakeFrame(&frame, capacity + 1U);
    CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_FULL, "overflow returns FULL");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 1, "drop counter increments");
    CHECK_EQ_INT(n5_ring_count(&ring), capacity, "drop newest keeps count full");
    CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_FULL, "second overflow FULL");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 2, "second drop counted");

    for (i = 1U; i <= capacity; i++) {
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "drain after overflow OK");
        CHECK_EQ_INT(out.seq, i, "drop-newest preserves oldest FIFO frames");
    }
    CHECK_TRUE(n5_ring_is_empty(&ring), "empty after drain");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 2, "drops remain cumulative after drain");

    MakeFrame(&frame, 500U);
    CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "push after drain OK");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 2, "drop counter unchanged by success");
    CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "pop after drain OK");
    CHECK_EQ_INT(out.seq, 500, "new frame present after drain");
}

static void TestRingWrapAndManyRounds(void)
{
    n5_ring_t ring;
    pw_sensor_frame_t frame;
    pw_sensor_frame_t out;
    uint32_t capacity = n5_ring_capacity();
    uint32_t half = capacity / 2U;
    uint32_t i;
    uint32_t round;

    CHECK_EQ_INT(n5_ring_init(&ring), N5_RING_OK, "wrap test init");
    for (i = 1U; i <= capacity; i++) {
        MakeFrame(&frame, i);
        CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "wrap prefill");
    }
    for (i = 1U; i <= half; i++) {
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "wrap first pop");
        CHECK_EQ_INT(out.seq, i, "wrap first half order");
    }
    CHECK_EQ_INT(n5_ring_count(&ring), half, "wrap count after half pop");

    for (i = capacity + 1U; i <= capacity + half; i++) {
        MakeFrame(&frame, i);
        CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "wrap push new");
    }
    CHECK_TRUE(n5_ring_is_full(&ring), "full after wrapped pushes");
    CHECK_EQ_INT(n5_ring_count(&ring), capacity, "count full after wrap");

    MakeFrame(&frame, 9999U);
    CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_FULL, "wrap overflow FULL");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 1, "wrap drop count 1");

    for (i = half + 1U; i <= capacity; i++) {
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "wrap pop old");
        CHECK_EQ_INT(out.seq, i, "wrap old head order");
    }
    for (i = capacity + 1U; i <= capacity + half; i++) {
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "wrap pop wrapped");
        CHECK_EQ_INT(out.seq, i, "wrap wrapped order");
    }
    CHECK_TRUE(n5_ring_is_empty(&ring), "wrap queue empty after drain");

    /* Many full fill/drain cycles. */
    CHECK_EQ_INT(n5_ring_reset(&ring), N5_RING_OK, "reset before rounds");
    CHECK_TRUE(n5_ring_is_empty(&ring), "empty after reset");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "drop reset to 0");
    for (round = 0U; round < 50U; round++) {
        for (i = 0U; i < capacity; i++) {
            MakeFrame(&frame, round * 100U + i + 1U);
            CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "round push");
        }
        CHECK_EQ_INT(n5_ring_count(&ring), capacity, "round full count");
        for (i = 0U; i < capacity; i++) {
            CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "round pop");
            CHECK_EQ_INT(out.seq, round * 100U + i + 1U, "round FIFO seq");
        }
        CHECK_TRUE(n5_ring_is_empty(&ring), "round empty after drain");
    }
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "rounds produced no drops");

    /* 1000 single push/pop cycles exercise index wraparound repeatedly. */
    for (i = 1U; i <= 1000U; i++) {
        MakeFrame(&frame, i);
        CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "cycle push");
        CHECK_EQ_INT(n5_ring_count(&ring), 1, "cycle count 1");
        CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "cycle pop");
        CHECK_EQ_INT(out.seq, i, "cycle seq");
        CHECK_EQ_INT(n5_ring_count(&ring), 0, "cycle count 0");
    }
}

static void TestRingCopyAndNull(void)
{
    n5_ring_t ring;
    pw_sensor_frame_t frame;
    pw_sensor_frame_t out;
    pw_sensor_frame_t out2;

    CHECK_EQ_INT(n5_ring_init(&ring), N5_RING_OK, "copy test init");
    MakeFrame(&frame, 77U);
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 33.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set temp for copy test");
    CHECK_EQ_INT(n5_ring_push(&ring, &frame), N5_RING_OK, "copy push");
    frame.seq = 999U;
    frame.uptime_ms = 999000U;
    frame.temp_c = 99.0f;
    memset(&out, 0, sizeof(out));
    CHECK_EQ_INT(n5_ring_pop(&ring, &out), N5_RING_OK, "copy pop");
    CHECK_EQ_INT(out.seq, 77, "queued frame copied by value (seq)");
    CHECK_EQ_INT(out.uptime_ms, 77000, "queued frame copied by value (uptime)");
    CHECK_NEAR(out.temp_c, 33.5f, 0.001f, "queued frame copied by value (temp)");

    out.seq = 555U;
    out.uptime_ms = 555000U;
    CHECK_EQ_INT(n5_ring_push(&ring, &out), N5_RING_OK, "push mutated popped frame");
    out.seq = 1U;
    memset(&out2, 0, sizeof(out2));
    CHECK_EQ_INT(n5_ring_pop(&ring, &out2), N5_RING_OK, "pop second copy");
    CHECK_EQ_INT(out2.seq, 555, "second copy retains pushed value");
    CHECK_EQ_INT(out2.uptime_ms, 555000, "second copy uptime retained");

    /* NULL API protection and drop counter integrity. */
    CHECK_EQ_INT(n5_ring_push(NULL, &frame), N5_RING_ERR_ARGUMENT, "push NULL ring rejected");
    CHECK_EQ_INT(n5_ring_push(&ring, NULL), N5_RING_ERR_ARGUMENT, "push NULL frame rejected");
    CHECK_EQ_INT(n5_ring_dropped(&ring), 0, "NULL frame does not count as drop");
    CHECK_EQ_INT(n5_ring_pop(NULL, &out), N5_RING_ERR_ARGUMENT, "pop NULL ring rejected");
    CHECK_EQ_INT(n5_ring_pop(&ring, NULL), N5_RING_ERR_ARGUMENT, "pop NULL out rejected");
    CHECK_EQ_INT(n5_ring_reset(NULL), N5_RING_ERR_ARGUMENT, "reset NULL rejected");
    CHECK_TRUE(n5_ring_is_empty(NULL), "is_empty NULL true");
    CHECK_TRUE(!n5_ring_is_full(NULL), "is_full NULL false");
    CHECK_EQ_INT(n5_ring_count(NULL), 0, "count NULL 0");
    CHECK_EQ_INT(n5_ring_dropped(NULL), 0, "dropped NULL 0");
}

int main(void)
{
    TestPayloadIa1();
    TestPayloadIs1();
    TestPayloadSf1();
    TestPayloadInvalidSimulatedAndLimits();
    TestPayloadTimeAndAllFields();
    TestPayloadArgumentsAndBuffer();
    TestRingInitAndFifo();
    TestRingFullAndDropNewest();
    TestRingWrapAndManyRounds();
    TestRingCopyAndNull();

    printf("N5-B host logic tests: %d checks, %d failures\n", g_checks, g_failures);
    if (g_failures != 0) {
        printf("N5_B_TESTS_FAILED\n");
        return 1;
    }
    printf("N5_B_TESTS_PASSED\n");
    return 0;
}
