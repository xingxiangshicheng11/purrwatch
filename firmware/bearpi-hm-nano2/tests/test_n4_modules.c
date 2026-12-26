/*
 * Host-only logic tests for N4-B sensor_frame and weight_sim modules.
 * No board SDK, GPIO, I2C, ADC, PWM or MQTT dependency.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sensor_frame.h"
#include "weight_sim.h"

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
        printf("FAIL: %s (line %d): got %.0f expected %.0f\n", msg, __LINE__, (double)a_, (double)e_); \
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
        printf("FAIL: %s (line %d): got %.4f expected %.4f\n", msg, __LINE__, (double)(actual), (double)(expected)); \
    } \
} while (0)

static void CheckSampleSourceSimulated(const weight_sim_sample_t *sample, const char *msg)
{
    CHECK_EQ_INT(sample->source, PW_SOURCE_SIMULATED, msg);
}

static void TestWeightInitAndBasicScenarios(void)
{
    weight_sim_t sim;
    weight_sim_sample_t food;
    weight_sim_sample_t water;
    int32_t food_raw_before_tare;

    CHECK_EQ_INT(weight_sim_init(&sim), WEIGHT_SIM_OK, "init returns OK");

    /* 1. Initial empty state. */
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food after init");
    CHECK_EQ_INT(food.valid, 1, "food initial valid");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "food initial weight 0");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_EMPTY, "food initial state EMPTY");
    CHECK_EQ_INT(food.calibrated, 0, "food initial uncalibrated");
    CHECK_EQ_INT(food.tared, 0, "food initial not tared");
    CHECK_EQ_INT(food.raw_counts, 0, "food initial raw 0");
    CHECK_EQ_INT(food.zero_offset_counts, 0, "food initial zero offset 0");
    CHECK_EQ_INT(food.status, WEIGHT_SIM_OK, "food initial status OK");
    CheckSampleSourceSimulated(&food, "food initial source SIMULATED");

    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "read water after init");
    CHECK_NEAR(water.weight_g, 0.0f, 0.001f, "water initial weight 0");
    CHECK_EQ_INT(water.state, WEIGHT_SIM_STATE_EMPTY, "water initial state EMPTY");
    CheckSampleSourceSimulated(&water, "water initial source SIMULATED");

    /* 2. Food +100 g. */
    CHECK_EQ_INT(weight_sim_add(&sim, WEIGHT_SIM_CHANNEL_FOOD, 100.0f), WEIGHT_SIM_OK, "food add 100");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food 100");
    CHECK_NEAR(food.weight_g, 100.0f, 0.001f, "food weight 100");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_NORMAL, "food state NORMAL at 100");
    CHECK_EQ_INT(food.raw_counts, 8000, "food raw 100g at default factor");
    CheckSampleSourceSimulated(&food, "food 100 source SIMULATED");

    /* 3. Food -20 g. */
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_FOOD, 20.0f), WEIGHT_SIM_OK, "food consume 20");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food 80");
    CHECK_NEAR(food.weight_g, 80.0f, 0.001f, "food weight 80");
    CHECK_EQ_INT(food.raw_counts, 6400, "food raw 80g");

    /* 4. Water +200 g. */
    CHECK_EQ_INT(weight_sim_add(&sim, WEIGHT_SIM_CHANNEL_WATER, 200.0f), WEIGHT_SIM_OK, "water add 200");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "read water 200");
    CHECK_NEAR(water.weight_g, 200.0f, 0.001f, "water weight 200");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food unchanged");
    CHECK_NEAR(food.weight_g, 80.0f, 0.001f, "food independent of water add");

    /* 5. Water -50 g. */
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_WATER, 50.0f), WEIGHT_SIM_OK, "water consume 50");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "read water 150");
    CHECK_NEAR(water.weight_g, 150.0f, 0.001f, "water weight 150");

    /* 6. Food tare. */
    food_raw_before_tare = food.raw_counts;
    CHECK_EQ_INT(weight_sim_tare(&sim, WEIGHT_SIM_CHANNEL_FOOD), WEIGHT_SIM_OK, "food tare");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food tared");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "food weight 0 after tare");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_TARED, "food state TARED");
    CHECK_EQ_INT(food.tared, 1, "food tared flag");
    CHECK_EQ_INT(food.zero_offset_counts, food_raw_before_tare, "zero offset equals prior raw");
    CHECK_EQ_INT(food.raw_counts, food.zero_offset_counts, "tared raw equals zero offset");

    /* 7. Food +30 g after tare. */
    CHECK_EQ_INT(weight_sim_add(&sim, WEIGHT_SIM_CHANNEL_FOOD, 30.0f), WEIGHT_SIM_OK, "food add 30 after tare");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food 30 after tare");
    CHECK_NEAR(food.weight_g, 30.0f, 0.001f, "food weight 30 after tare");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_NORMAL, "food state NORMAL after tare add");
    CHECK_EQ_INT(food.tared, 1, "food tared flag retained");
    CHECK_EQ_INT(food.raw_counts, food.zero_offset_counts + 2400, "raw reflects 30g over zero");

    /* 8. Simulated calibration on water. */
    CHECK_EQ_INT(weight_sim_calibrate(&sim, WEIGHT_SIM_CHANNEL_WATER, 200.0f), WEIGHT_SIM_OK, "water calibrate 200g");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "read water after calibrate");
    CHECK_EQ_INT(water.calibrated, 1, "water calibrated flag");
    CHECK_NEAR(water.counts_per_g, 100.0f, 0.01f, "water calibrated factor 100 counts/g");
    CHECK_NEAR(water.weight_g, 200.0f, 0.001f, "water known weight after calibrate");
    CHECK_EQ_INT(water.state, WEIGHT_SIM_STATE_NORMAL, "water state NORMAL after calibrate");
    CHECK_EQ_INT(water.raw_counts, 20000, "water raw after calibrate");
    CheckSampleSourceSimulated(&water, "water calibrated source SIMULATED");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "food unaffected by water calibration");
    CHECK_NEAR(food.weight_g, 30.0f, 0.001f, "food weight unaffected by water calibration");

    /* 12. Reset restores initial state. */
    CHECK_EQ_INT(weight_sim_reset(&sim), WEIGHT_SIM_OK, "reset all");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read food after reset");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "food reset weight 0");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_EMPTY, "food reset state EMPTY");
    CHECK_EQ_INT(food.calibrated, 0, "food reset calibrated 0");
    CHECK_EQ_INT(food.tared, 0, "food reset tared 0");
    CHECK_EQ_INT(food.zero_offset_counts, 0, "food reset zero offset 0");
    CHECK_EQ_INT(food.raw_counts, 0, "food reset raw 0");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "read water after reset");
    CHECK_NEAR(water.weight_g, 0.0f, 0.001f, "water reset weight 0");
    CHECK_EQ_INT(water.state, WEIGHT_SIM_STATE_EMPTY, "water reset state EMPTY");
    CHECK_EQ_INT(water.calibrated, 0, "water reset calibrated 0");
    CHECK_EQ_INT(water.tared, 0, "water reset tared 0");
}

static void TestWeightErrorsAndIndependence(void)
{
    weight_sim_t sim;
    weight_sim_sample_t food;
    weight_sim_sample_t water;
    weight_sim_t uninit;

    /* 9. Invalid calibration arguments and zero-division guard. */
    CHECK_EQ_INT(weight_sim_init(&sim), WEIGHT_SIM_OK, "init for invalid calibration");
    CHECK_EQ_INT(weight_sim_calibrate(&sim, WEIGHT_SIM_CHANNEL_FOOD, 0.0f),
                 WEIGHT_SIM_ERR_CALIBRATION, "calibrate zero rejected");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food),
                 WEIGHT_SIM_ERR_STATE, "reading error channel fails");
    CHECK_EQ_INT(food.valid, 0, "invalid calibration channel not valid");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_ERROR, "invalid calibration state ERROR");
    CHECK_EQ_INT(food.weight_g, 0, "invalid calibration sample not reported as valid 0g");
    CheckSampleSourceSimulated(&food, "invalid calibration sample source SIMULATED");

    CHECK_EQ_INT(weight_sim_calibrate(&sim, WEIGHT_SIM_CHANNEL_WATER, -5.0f),
                 WEIGHT_SIM_ERR_CALIBRATION, "calibrate negative rejected");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water),
                 WEIGHT_SIM_ERR_STATE, "water error read fails");
    CHECK_EQ_INT(water.valid, 0, "water invalid calibration not valid");
    CHECK_EQ_INT(weight_sim_reset_channel(&sim, WEIGHT_SIM_CHANNEL_WATER), WEIGHT_SIM_OK,
                 "reset water after invalid calibration");
    CHECK_EQ_INT(weight_sim_calibrate(&sim, WEIGHT_SIM_CHANNEL_WATER, WEIGHT_SIM_MAX_WEIGHT_G + 1.0f),
                 WEIGHT_SIM_ERR_CALIBRATION, "calibrate above max rejected");

    /* Recover a channel via reset_channel. */
    CHECK_EQ_INT(weight_sim_reset_channel(&sim, WEIGHT_SIM_CHANNEL_FOOD), WEIGHT_SIM_OK, "reset food channel");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "food recovered by reset_channel");
    CHECK_EQ_INT(food.valid, 1, "food valid after reset_channel");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_EMPTY, "food EMPTY after reset_channel");

    /* Negative values and overflow are rejected without corrupting state. */
    CHECK_EQ_INT(weight_sim_set_weight(&sim, WEIGHT_SIM_CHANNEL_FOOD, -1.0f), WEIGHT_SIM_ERR_RANGE,
                 "set negative weight rejected");
    CHECK_EQ_INT(weight_sim_add(&sim, WEIGHT_SIM_CHANNEL_FOOD, -10.0f), WEIGHT_SIM_ERR_RANGE,
                 "add negative weight rejected");
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_FOOD, -1.0f), WEIGHT_SIM_ERR_RANGE,
                 "consume negative weight rejected");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "food still valid after negatives");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "food unchanged after negatives");

    /* 10. Consuming more than current weight is rejected. */
    CHECK_EQ_INT(weight_sim_add(&sim, WEIGHT_SIM_CHANNEL_FOOD, 50.0f), WEIGHT_SIM_OK, "food add 50");
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_FOOD, 60.0f),
                 WEIGHT_SIM_ERR_INSUFFICIENT, "consume over current rejected");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read after over-consume");
    CHECK_NEAR(food.weight_g, 50.0f, 0.001f, "weight unchanged after over-consume");
    CHECK_EQ_INT(food.valid, 1, "still valid after over-consume");
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_FOOD, 50.0f), WEIGHT_SIM_OK, "consume exact weight");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "read zero after exact consume");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "weight zero after exact consume");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_EMPTY, "state EMPTY after exact consume");
    CHECK_EQ_INT(weight_sim_consume(&sim, WEIGHT_SIM_CHANNEL_FOOD, 1.0f),
                 WEIGHT_SIM_ERR_INSUFFICIENT, "consume from zero rejected");

    /* 11. FOOD and WATER channels are independent. */
    CHECK_EQ_INT(weight_sim_reset(&sim), WEIGHT_SIM_OK, "reset for independence test");
    CHECK_EQ_INT(weight_sim_set_weight(&sim, WEIGHT_SIM_CHANNEL_FOOD, 100.0f), WEIGHT_SIM_OK, "food set 100");
    CHECK_EQ_INT(weight_sim_set_weight(&sim, WEIGHT_SIM_CHANNEL_WATER, 200.0f), WEIGHT_SIM_OK, "water set 200");
    CHECK_EQ_INT(weight_sim_tare(&sim, WEIGHT_SIM_CHANNEL_FOOD), WEIGHT_SIM_OK, "food tare independent");
    CHECK_EQ_INT(weight_sim_calibrate(&sim, WEIGHT_SIM_CHANNEL_WATER, 150.0f), WEIGHT_SIM_OK,
                 "water calibrate independent");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, &food), WEIGHT_SIM_OK, "food read");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_WATER, &water), WEIGHT_SIM_OK, "water read");
    CHECK_NEAR(food.weight_g, 0.0f, 0.001f, "food tared 0");
    CHECK_EQ_INT(food.tared, 1, "food tared");
    CHECK_EQ_INT(food.calibrated, 0, "food not calibrated by water");
    CHECK_NEAR(water.weight_g, 150.0f, 0.001f, "water calibrated known 150");
    CHECK_EQ_INT(water.calibrated, 1, "water calibrated");
    CHECK_EQ_INT(water.tared, 0, "water not tared by food");

    /* 14. Uninitialized/invalid reads cannot masquerade as valid 0g. */
    memset(&uninit, 0, sizeof(uninit));
    CHECK_EQ_INT(weight_sim_read(&uninit, WEIGHT_SIM_CHANNEL_FOOD, &food),
                 WEIGHT_SIM_ERR_ARGUMENT, "read uninitialized sim rejected");
    CHECK_EQ_INT(food.valid, 0, "uninitialized read invalid");
    CHECK_EQ_INT(food.weight_g, 0, "uninitialized read not valid 0g");
    CHECK_EQ_INT(food.state, WEIGHT_SIM_STATE_ERROR, "uninitialized read state ERROR");
    CHECK_EQ_INT(weight_sim_read(NULL, WEIGHT_SIM_CHANNEL_FOOD, &food),
                 WEIGHT_SIM_ERR_ARGUMENT, "read NULL sim rejected");
    CHECK_EQ_INT(food.valid, 0, "NULL sim sample invalid");
    CHECK_EQ_INT(weight_sim_read(&sim, WEIGHT_SIM_CHANNEL_FOOD, NULL),
                 WEIGHT_SIM_ERR_ARGUMENT, "read NULL sample rejected");
    CHECK_EQ_INT(weight_sim_read(&sim, (weight_sim_channel_t)99, &food),
                 WEIGHT_SIM_ERR_ARGUMENT, "read invalid channel rejected");
    CHECK_EQ_INT(food.valid, 0, "invalid channel sample invalid");

    /* 13. All samples, including failed reads, keep source SIMULATED and never valid-0g. */
    CheckSampleSourceSimulated(&food, "invalid read source SIMULATED");
    CHECK_EQ_INT(weight_sim_init(NULL), WEIGHT_SIM_ERR_ARGUMENT, "init NULL sim rejected");
    CHECK_EQ_INT(weight_sim_reset(NULL), WEIGHT_SIM_ERR_ARGUMENT, "reset NULL sim rejected");
}

static void TestSensorFrame(void)
{
    pw_sensor_frame_t frame;
    pw_sensor_frame_t *null_frame = NULL;

    memset(&frame, 0xA5, sizeof(frame));
    pw_sensor_frame_init(&frame, 7U, 12345U);
    CHECK_EQ_INT(frame.seq, 7, "frame seq");
    CHECK_EQ_INT(frame.uptime_ms, 12345, "frame uptime_ms");
    CHECK_EQ_INT(frame.ts_ms, 0, "frame ts_ms initially 0");
    CHECK_EQ_INT(frame.time_valid, 0, "frame time_valid initially 0");
    CHECK_EQ_INT(frame.temp_meta.valid, 0, "temp initial invalid");
    CHECK_EQ_INT(frame.temp_meta.source, PW_SOURCE_NONE, "temp initial source NONE");
    CHECK_EQ_INT(frame.temp_meta.status, PW_FRAME_STATUS_UNSET, "temp initial status UNSET");
    CHECK_EQ_INT(frame.humidity_meta.valid, 0, "humidity initial invalid");
    CHECK_EQ_INT(frame.light_meta.valid, 0, "light initial invalid");
    CHECK_EQ_INT(frame.pir_meta.valid, 0, "pir initial invalid");
    CHECK_EQ_INT(frame.pir_state, PW_PIR_STATE_UNKNOWN, "pir state UNKNOWN");
    CHECK_EQ_INT(frame.mq2_adc_meta.valid, 0, "mq2 initial invalid");
    CHECK_EQ_INT(frame.mq2_adc_mv, 0, "mq2 initial mv 0");
    CHECK_EQ_INT(frame.food_meta.valid, 0, "food initial invalid");
    CHECK_EQ_INT(frame.water_meta.valid, 0, "water initial invalid");
    CHECK_EQ_INT(frame.beep_meta.valid, 0, "beep initial invalid");
    CHECK_EQ_INT(frame.beep_off, 0, "beep initial off unknown");

    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 0U, 0U), PW_FRAME_OK, "set time invalid 0");
    CHECK_EQ_INT(frame.ts_ms, 0, "time invalid ts 0");
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798000000000ULL, 0U), PW_FRAME_OK,
                 "set time nonzero but invalid forced 0");
    CHECK_EQ_INT(frame.ts_ms, 0, "invalid wall time forced zero");
    CHECK_EQ_INT(frame.time_valid, 0, "invalid wall time time_valid 0");
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798000000000ULL, 1U), PW_FRAME_OK,
                 "set valid wall time");
    CHECK_EQ_INT(frame.time_valid, 1, "valid wall time flag");
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 0U, 1U), PW_FRAME_ERR_ARGUMENT,
                 "valid time with ts 0 rejected");
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798000000000ULL, 2U), PW_FRAME_ERR_ARGUMENT,
                 "invalid time_valid rejected");

    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 25.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set temp valid");
    CHECK_EQ_INT(frame.temp_meta.valid, 1, "temp valid");
    CHECK_EQ_INT(frame.temp_meta.source, PW_SOURCE_HARDWARE, "temp source hardware");
    CHECK_NEAR(frame.temp_c, 25.5f, 0.001f, "temp value");
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 99.0f, -17, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record temp failure");
    CHECK_EQ_INT(frame.temp_meta.valid, 0, "temp failure invalid");
    CHECK_EQ_INT(frame.temp_meta.status, -17, "temp failure status propagated");
    CHECK_NEAR(frame.temp_c, 0.0f, 0.001f, "temp failure clears stale value");
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 26.0f, 0, PW_SOURCE_NONE),
                 PW_FRAME_ERR_ARGUMENT, "temp source none rejected");
    CHECK_EQ_INT(frame.temp_meta.valid, 0, "temp source none invalid");

    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 48.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set humidity valid");
    CHECK_NEAR(frame.humidity_pct, 48.5f, 0.001f, "humidity value");
    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 0.0f, -18, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record humidity failure");
    CHECK_EQ_INT(frame.humidity_meta.valid, 0, "humidity failure invalid");
    CHECK_NEAR(frame.humidity_pct, 0.0f, 0.001f, "humidity failure clears stale value");

    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 123.4f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set light valid");
    CHECK_NEAR(frame.light_lux, 123.4f, 0.01f, "light value");
    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 0.0f, -4, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record light failure");
    CHECK_EQ_INT(frame.light_meta.valid, 0, "light failure invalid");
    CHECK_NEAR(frame.light_lux, 0.0f, 0.001f, "light failure clears stale value");

    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_MOTION, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set PIR motion");
    CHECK_EQ_INT(frame.pir_meta.valid, 1, "PIR motion valid");
    CHECK_EQ_INT(frame.pir_state, PW_PIR_STATE_MOTION, "PIR motion state");
    CHECK_EQ_INT(frame.pir_meta.source, PW_SOURCE_HARDWARE, "PIR source hardware");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_IDLE, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set PIR idle");
    CHECK_EQ_INT(frame.pir_state, PW_PIR_STATE_IDLE, "PIR idle state");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_IDLE, -3, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record PIR failure");
    CHECK_EQ_INT(frame.pir_meta.valid, 0, "PIR failure invalid");
    CHECK_EQ_INT(frame.pir_state, PW_PIR_STATE_ERROR, "PIR failure state ERROR");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_UNKNOWN, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_RANGE, "PIR unknown state rejected");
    CHECK_EQ_INT(frame.pir_meta.valid, 0, "PIR invalid state invalid");

    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set MQ2 ADC 87mV");
    CHECK_EQ_INT(frame.mq2_adc_meta.valid, 1, "MQ2 valid");
    CHECK_EQ_INT(frame.mq2_adc_mv, 87U, "MQ2 ADC mV value");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 3601U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_RANGE, "MQ2 over 3600mV rejected");
    CHECK_EQ_INT(frame.mq2_adc_meta.valid, 0, "MQ2 range failure invalid");
    CHECK_EQ_INT(frame.mq2_adc_mv, 0U, "MQ2 range failure clears value");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, -2, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record MQ2 ADC failure");
    CHECK_EQ_INT(frame.mq2_adc_meta.valid, 0, "MQ2 ADC failure invalid");
    CHECK_EQ_INT(frame.mq2_adc_mv, 0U, "MQ2 failure clears stale mV");

    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, 100.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "set food weight simulated");
    CHECK_EQ_INT(frame.food_meta.valid, 1, "food weight valid");
    CHECK_EQ_INT(frame.food_meta.source, PW_SOURCE_SIMULATED, "food weight source SIMULATED");
    CHECK_NEAR(frame.food_g, 100.0f, 0.001f, "food weight value");
    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, -1.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_ERR_RANGE, "negative food weight rejected");
    CHECK_EQ_INT(frame.food_meta.valid, 0, "negative food weight invalid");
    CHECK_NEAR(frame.food_g, 0.0f, 0.001f, "negative food weight cleared");

    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 200.0f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "set water weight simulated");
    CHECK_EQ_INT(frame.water_meta.valid, 1, "water weight valid");
    CHECK_EQ_INT(frame.water_meta.source, PW_SOURCE_SIMULATED, "water weight source SIMULATED");
    CHECK_NEAR(frame.water_g, 200.0f, 0.001f, "water weight value");
    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 50.0f, -5, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "record water weight failure");
    CHECK_EQ_INT(frame.water_meta.valid, 0, "water weight failure invalid");
    CHECK_NEAR(frame.water_g, 0.0f, 0.001f, "water weight failure clears stale value");

    CHECK_EQ_INT(pw_sensor_frame_set_beep_off(&frame, 1U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set beep off");
    CHECK_EQ_INT(frame.beep_meta.valid, 1, "beep off valid");
    CHECK_EQ_INT(frame.beep_off, 1U, "beep_off 1");
    CHECK_EQ_INT(pw_sensor_frame_set_beep_off(&frame, 2U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_RANGE, "beep_off 2 rejected");
    CHECK_EQ_INT(frame.beep_meta.valid, 0, "beep_off invalid");
    CHECK_EQ_INT(frame.beep_off, 0U, "beep_off cleared on error");
    CHECK_EQ_INT(pw_sensor_frame_set_beep_off(&frame, 1U, -9, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "record beep failure");
    CHECK_EQ_INT(frame.beep_meta.valid, 0, "beep failure invalid");

    /* clear_measurements keeps header/time but invalidates all fields. */
    pw_sensor_frame_init(&frame, 8U, 20000U);
    CHECK_EQ_INT(pw_sensor_frame_set_time(&frame, 1798000000000ULL, 1U), PW_FRAME_OK,
                 "set valid time before clear");
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 26.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set temp before clear");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "set mq2 before clear");
    pw_sensor_frame_clear_measurements(&frame);
    CHECK_EQ_INT(frame.seq, 8, "clear keeps seq");
    CHECK_EQ_INT(frame.uptime_ms, 20000, "clear keeps uptime");
    CHECK_EQ_INT(frame.ts_ms, 1798000000000ULL, "clear keeps ts_ms header");
    CHECK_EQ_INT(frame.time_valid, 1, "clear keeps time_valid header");
    CHECK_EQ_INT(frame.temp_meta.valid, 0, "clear invalidates temp");
    CHECK_NEAR(frame.temp_c, 0.0f, 0.001f, "clear zeroes temp");
    CHECK_EQ_INT(frame.mq2_adc_meta.valid, 0, "clear invalidates mq2");
    CHECK_EQ_INT(frame.mq2_adc_mv, 0U, "clear zeroes mq2");
    CHECK_EQ_INT(frame.pir_state, PW_PIR_STATE_UNKNOWN, "clear resets pir state");

    CHECK_EQ_INT(pw_sensor_frame_set_temperature(null_frame, 1.0f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_ARGUMENT, "null frame rejected");
    pw_sensor_frame_init(NULL, 1U, 1U);
    pw_sensor_frame_clear_measurements(NULL);
}

int main(void)
{
    TestWeightInitAndBasicScenarios();
    TestWeightErrorsAndIndependence();
    TestSensorFrame();

    printf("N4-B host logic tests: %d checks, %d failures\n", g_checks, g_failures);
    if (g_failures != 0) {
        printf("N4_B_TESTS_FAILED\n");
        return 1;
    }
    printf("N4_B_TESTS_PASSED\n");
    return 0;
}
