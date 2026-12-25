/*
 * N5-D host tests: per-board node identity/topic isolation and payload field
 * isolation. Compile once per board macro:
 *   -DN4_BOARD_IA1, -DN4_BOARD_IS1, -DN4_BOARD_SF1
 * No SDK/Wi-Fi/MQTT/GPIO dependency.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "n4_board_config.h"
#include "n5_identity.h"
#include "n5_payload.h"

#if defined(N4_BOARD_IA1)
#define EXPECT_NODE "env-01"
#define EXPECT_NAME "IA1"
#define EXPECT_USE_IA1 1
#define EXPECT_USE_IS1 0
#define EXPECT_USE_SF1 0
#elif defined(N4_BOARD_IS1)
#define EXPECT_NODE "pir-01"
#define EXPECT_NAME "IS1"
#define EXPECT_USE_IA1 0
#define EXPECT_USE_IS1 1
#define EXPECT_USE_SF1 0
#elif defined(N4_BOARD_SF1)
#define EXPECT_NODE "smoke-01"
#define EXPECT_NAME "SF1"
#define EXPECT_USE_IA1 0
#define EXPECT_USE_IS1 0
#define EXPECT_USE_SF1 1
#else
#error "Compile this test with N4_BOARD_IA1, N4_BOARD_IS1 or N4_BOARD_SF1"
#endif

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

#define CHECK_CONTAINS(haystack, needle, msg) do { \
    const char *h_ = (haystack); \
    const char *n_ = (needle); \
    g_checks++; \
    if (h_ == NULL || n_ == NULL || strstr(h_, n_) == NULL) { \
        g_failures++; \
        printf("FAIL: %s (line %d): missing [%s] in [%s]\n", msg, __LINE__, \
               n_ ? n_ : "(null)", h_ ? h_ : "(null)"); \
    } \
} while (0)

#define CHECK_NOT_CONTAINS(haystack, needle, msg) do { \
    const char *h_ = (haystack); \
    const char *n_ = (needle); \
    g_checks++; \
    if (h_ != NULL && n_ != NULL && strstr(h_, n_) != NULL) { \
        g_failures++; \
        printf("FAIL: %s (line %d): unexpected [%s] in [%s]\n", msg, __LINE__, \
               n_ ? n_ : "(null)", h_ ? h_ : "(null)"); \
    } \
} while (0)

static void TestBoardConfigAndIdentity(void)
{
    char buf[128];
    char telemetry[128];
    char status[128];
    char client[128];
    char fallback[128];
    const unsigned char mac[6] = { 0x00U, 0x00U, 0x73U, 0x5bU, 0x41U, 0x5aU };
    const unsigned char mac2[6] = { 0x00U, 0x00U, 0x73U, 0x5bU, 0x41U, 0x5bU };

    CHECK_STR_EQ(N4_BOARD_NAME, EXPECT_NAME, "compiled board name");
    CHECK_STR_EQ(N4_BOARD_NODE_ID, EXPECT_NODE, "compiled board node id");
    CHECK_EQ_INT(N4_BOARD_USE_IA1, EXPECT_USE_IA1, "IA1 use flag");
    CHECK_EQ_INT(N4_BOARD_USE_IS1, EXPECT_USE_IS1, "IS1 use flag");
    CHECK_EQ_INT(N4_BOARD_USE_SF1, EXPECT_USE_SF1, "SF1 use flag");
    CHECK_EQ_INT(EXPECT_USE_IA1 + EXPECT_USE_IS1 + EXPECT_USE_SF1, 1, "exactly one board profile");

    CHECK_EQ_INT(n5_identity_build_telemetry_topic(N4_BOARD_NODE_ID, telemetry, sizeof(telemetry)),
                 N5_IDENTITY_OK, "board telemetry topic build");
    CHECK_EQ_INT(n5_identity_build_status_topic(N4_BOARD_NODE_ID, status, sizeof(status)),
                 N5_IDENTITY_OK, "board status topic build");
    (void)snprintf(buf, sizeof(buf), "pet/sensor/%s/telemetry", EXPECT_NODE);
    CHECK_STR_EQ(telemetry, buf, "board telemetry topic exact");
    (void)snprintf(buf, sizeof(buf), "pet/sensor/%s/status", EXPECT_NODE);
    CHECK_STR_EQ(status, buf, "board status topic exact");
    CHECK_EQ_INT(n5_identity_build_client_id(N4_BOARD_NODE_ID, mac, client, sizeof(client)),
                 N5_IDENTITY_OK, "board client id build");
    (void)snprintf(buf, sizeof(buf), "purrwatch-%s-0000735b415a", EXPECT_NODE);
    CHECK_STR_EQ(client, buf, "board client id exact");
    CHECK_EQ_INT(n5_identity_build_fallback_client_id(N4_BOARD_NODE_ID, fallback, sizeof(fallback)),
                 N5_IDENTITY_OK, "board fallback client id build");
    (void)snprintf(buf, sizeof(buf), "purrwatch-%s-n5c", EXPECT_NODE);
    CHECK_STR_EQ(fallback, buf, "board fallback client id exact");

    CHECK_EQ_INT(n5_identity_build_client_id(N4_BOARD_NODE_ID, mac2, buf, sizeof(buf)),
                 N5_IDENTITY_OK, "second mac client id");
    CHECK_TRUE(strcmp(buf, client) != 0, "different MAC yields different client id");
}

static void TestIdentityIsolation(void)
{
    const char *nodes[3] = { "env-01", "pir-01", "smoke-01" };
    const unsigned char mac[6] = { 0x00U, 0x00U, 0x73U, 0x5bU, 0x41U, 0x5aU };
    char telemetry[3][96];
    char status[3][96];
    char client[3][96];
    char expected[128];
    int i;
    int j;

    for (i = 0; i < 3; i++) {
        CHECK_EQ_INT(n5_identity_build_telemetry_topic(nodes[i], telemetry[i], sizeof(telemetry[i])),
                     N5_IDENTITY_OK, "isolation telemetry topic");
        CHECK_EQ_INT(n5_identity_build_status_topic(nodes[i], status[i], sizeof(status[i])),
                     N5_IDENTITY_OK, "isolation status topic");
        CHECK_EQ_INT(n5_identity_build_client_id(nodes[i], mac, client[i], sizeof(client[i])),
                     N5_IDENTITY_OK, "isolation client id");
        (void)snprintf(expected, sizeof(expected), "pet/sensor/%s/telemetry", nodes[i]);
        CHECK_STR_EQ(telemetry[i], expected, "isolation telemetry exact");
        (void)snprintf(expected, sizeof(expected), "pet/sensor/%s/status", nodes[i]);
        CHECK_STR_EQ(status[i], expected, "isolation status exact");
        (void)snprintf(expected, sizeof(expected), "purrwatch-%s-0000735b415a", nodes[i]);
        CHECK_STR_EQ(client[i], expected, "isolation client id exact");
    }
    for (i = 0; i < 3; i++) {
        for (j = i + 1; j < 3; j++) {
            CHECK_TRUE(strcmp(telemetry[i], telemetry[j]) != 0, "telemetry topics distinct");
            CHECK_TRUE(strcmp(status[i], status[j]) != 0, "status topics distinct");
            CHECK_TRUE(strcmp(client[i], client[j]) != 0, "client ids distinct");
        }
    }
}

static void TestIdentityArguments(void)
{
    char buf[128];
    const unsigned char mac[6] = { 0U, 0U, 0x73U, 0x5bU, 0x41U, 0x5aU };
    char long_id[70];
    char small[8];

    CHECK_EQ_INT(n5_identity_build_telemetry_topic(NULL, buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "NULL node rejected");
    CHECK_EQ_INT(n5_identity_build_telemetry_topic("", buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "empty node rejected");
    CHECK_EQ_INT(n5_identity_build_telemetry_topic("bad id", buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "bad char node rejected");
    CHECK_EQ_INT(n5_identity_build_status_topic("bad/id", buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "slash node rejected");
    CHECK_EQ_INT(n5_identity_build_client_id(NULL, mac, buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "client NULL node rejected");
    CHECK_EQ_INT(n5_identity_build_client_id("pir-01", NULL, buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "client NULL mac rejected");
    CHECK_EQ_INT(n5_identity_build_fallback_client_id("bad id", buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "fallback bad node rejected");
    memset(long_id, 'a', sizeof(long_id));
    long_id[64] = '\0';
    CHECK_EQ_INT(n5_identity_build_telemetry_topic(long_id, buf, sizeof(buf)),
                 N5_IDENTITY_OK, "64-char node id accepted");
    long_id[64] = 'a';
    long_id[65] = '\0';
    CHECK_EQ_INT(n5_identity_build_telemetry_topic(long_id, buf, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "65-char node id rejected");
    small[0] = 'X';
    CHECK_EQ_INT(n5_identity_build_telemetry_topic("pir-01", small, sizeof(small)),
                 N5_IDENTITY_ERR_BUFFER, "small topic buffer rejected");
    CHECK_EQ_INT(small[0], '\0', "small topic buffer cleared");
    small[0] = 'X';
    CHECK_EQ_INT(n5_identity_build_client_id("pir-01", mac, small, sizeof(small)),
                 N5_IDENTITY_ERR_BUFFER, "small client buffer rejected");
    CHECK_EQ_INT(small[0], '\0', "small client buffer cleared");
    small[0] = 'X';
    CHECK_EQ_INT(n5_identity_build_fallback_client_id("pir-01", small, sizeof(small)),
                 N5_IDENTITY_ERR_BUFFER, "small fallback buffer rejected");
    CHECK_EQ_INT(small[0], '\0', "small fallback buffer cleared");
    CHECK_EQ_INT(n5_identity_build_telemetry_topic("pir-01", NULL, sizeof(buf)),
                 N5_IDENTITY_ERR_ARGUMENT, "NULL topic buffer rejected");
    CHECK_EQ_INT(n5_identity_build_telemetry_topic("pir-01", buf, 0U),
                 N5_IDENTITY_ERR_ARGUMENT, "zero topic buffer rejected");
    CHECK_STR_EQ(n5_identity_status_name(N5_IDENTITY_OK), "OK", "identity status OK");
    CHECK_STR_EQ(n5_identity_status_name(N5_IDENTITY_ERR_BUFFER), "BUFFER", "identity status BUFFER");
}

static void TestPayloadBoardIsolation(void)
{
    pw_sensor_frame_t frame;
    n5_payload_t payload;
    char json[512];
    size_t len = 0U;

    pw_sensor_frame_init(&frame, 1U, 100U);
    CHECK_EQ_INT(pw_sensor_frame_set_food_weight(&frame, 123.5f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "set simulated food");
    CHECK_EQ_INT(pw_sensor_frame_set_water_weight(&frame, 456.5f, 0, PW_SOURCE_SIMULATED),
                 PW_FRAME_OK, "set simulated water");

#if defined(N4_BOARD_IA1)
    CHECK_EQ_INT(pw_sensor_frame_set_temperature(&frame, 24.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set temp");
    CHECK_EQ_INT(pw_sensor_frame_set_humidity(&frame, 56.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set humidity");
    CHECK_EQ_INT(pw_sensor_frame_set_light(&frame, 320.5f, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IA1 set light");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, N4_BOARD_NODE_ID, "normal", &payload),
                 N5_PAYLOAD_OK, "IA1 payload map");
    CHECK_EQ_INT(payload.has_temp_c, 1, "IA1 temp present");
    CHECK_EQ_INT(payload.has_humidity_pct, 1, "IA1 humidity present");
    CHECK_EQ_INT(payload.has_light_lux, 1, "IA1 light present");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "IA1 no PIR");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "IA1 no MQ2");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len), N5_PAYLOAD_OK, "IA1 JSON");
    CHECK_CONTAINS(json, "\"node_id\":\"env-01\"", "IA1 JSON node");
    CHECK_CONTAINS(json, "\"temp_c\":24.50", "IA1 JSON temp");
    CHECK_CONTAINS(json, "\"humidity\":56.50", "IA1 JSON humidity");
    CHECK_CONTAINS(json, "\"illuminance\":320.5", "IA1 JSON light");
    CHECK_NOT_CONTAINS(json, "pir_motion", "IA1 no PIR field");
    CHECK_NOT_CONTAINS(json, "smoke_mv", "IA1 no MQ2 field");
    CHECK_NOT_CONTAINS(json, "smoke_alarm", "IA1 no smoke_alarm");
    CHECK_NOT_CONTAINS(json, "ppm", "IA1 no ppm");
    CHECK_NOT_CONTAINS(json, "123.5", "IA1 simulated food not sent");
    CHECK_NOT_CONTAINS(json, "456.5", "IA1 simulated water not sent");
    CHECK_CONTAINS(json, "\"food_g\":null,\"water_g\":null", "IA1 weights null");
#elif defined(N4_BOARD_IS1)
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_MOTION, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IS1 set PIR motion");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, N4_BOARD_NODE_ID, "normal", &payload),
                 N5_PAYLOAD_OK, "IS1 payload map");
    CHECK_EQ_INT(payload.has_pir_motion, 1, "IS1 PIR present");
    CHECK_EQ_INT(payload.pir_motion, 1, "IS1 PIR motion true");
    CHECK_EQ_INT(payload.has_temp_c, 0, "IS1 no temp");
    CHECK_EQ_INT(payload.has_humidity_pct, 0, "IS1 no humidity");
    CHECK_EQ_INT(payload.has_light_lux, 0, "IS1 no light");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "IS1 no MQ2");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len), N5_PAYLOAD_OK, "IS1 JSON");
    CHECK_CONTAINS(json, "\"node_id\":\"pir-01\"", "IS1 JSON node");
    CHECK_CONTAINS(json, "\"pir_motion\":true", "IS1 JSON PIR");
    CHECK_NOT_CONTAINS(json, "temp_c", "IS1 no temp field");
    CHECK_NOT_CONTAINS(json, "humidity", "IS1 no humidity field");
    CHECK_NOT_CONTAINS(json, "illuminance", "IS1 no light field");
    CHECK_NOT_CONTAINS(json, "smoke_mv", "IS1 no MQ2 field");
    CHECK_NOT_CONTAINS(json, "smoke_alarm", "IS1 no smoke_alarm");
    CHECK_NOT_CONTAINS(json, "ppm", "IS1 no ppm");
    CHECK_NOT_CONTAINS(json, "cat", "IS1 PIR not cat presence");
    CHECK_NOT_CONTAINS(json, "123.5", "IS1 simulated food not sent");
    CHECK_NOT_CONTAINS(json, "456.5", "IS1 simulated water not sent");
    CHECK_CONTAINS(json, "\"food_g\":null,\"water_g\":null", "IS1 weights null");
    CHECK_EQ_INT(pw_sensor_frame_set_pir(&frame, PW_PIR_STATE_IDLE, -3, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "IS1 PIR failure");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, N4_BOARD_NODE_ID, "normal", &payload),
                 N5_PAYLOAD_OK, "IS1 invalid PIR map");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "IS1 invalid PIR omitted");
#elif defined(N4_BOARD_SF1)
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 87U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_OK, "SF1 set MQ2 87mV");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, N4_BOARD_NODE_ID, "normal", &payload),
                 N5_PAYLOAD_OK, "SF1 payload map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 1, "SF1 MQ2 present");
    CHECK_EQ_INT(payload.mq2_adc_mv, 87, "SF1 MQ2 raw mV");
    CHECK_EQ_INT(payload.has_temp_c, 0, "SF1 no temp");
    CHECK_EQ_INT(payload.has_humidity_pct, 0, "SF1 no humidity");
    CHECK_EQ_INT(payload.has_light_lux, 0, "SF1 no light");
    CHECK_EQ_INT(payload.has_pir_motion, 0, "SF1 no PIR");
    CHECK_EQ_INT(n5_payload_to_json(&payload, json, sizeof(json), &len), N5_PAYLOAD_OK, "SF1 JSON");
    CHECK_CONTAINS(json, "\"node_id\":\"smoke-01\"", "SF1 JSON node");
    CHECK_CONTAINS(json, "\"smoke_mv\":87", "SF1 JSON raw mV");
    CHECK_NOT_CONTAINS(json, "temp_c", "SF1 no temp field");
    CHECK_NOT_CONTAINS(json, "humidity", "SF1 no humidity field");
    CHECK_NOT_CONTAINS(json, "illuminance", "SF1 no light field");
    CHECK_NOT_CONTAINS(json, "pir_motion", "SF1 no PIR field");
    CHECK_NOT_CONTAINS(json, "smoke_alarm", "SF1 no smoke_alarm");
    CHECK_NOT_CONTAINS(json, "ppm", "SF1 no ppm");
    CHECK_NOT_CONTAINS(json, "beep", "SF1 no beep field");
    CHECK_NOT_CONTAINS(json, "123.5", "SF1 simulated food not sent");
    CHECK_NOT_CONTAINS(json, "456.5", "SF1 simulated water not sent");
    CHECK_CONTAINS(json, "\"food_g\":null,\"water_g\":null", "SF1 weights null");
    CHECK_EQ_INT(pw_sensor_frame_set_mq2_adc(&frame, 3601U, 0, PW_SOURCE_HARDWARE),
                 PW_FRAME_ERR_RANGE, "SF1 MQ2 over range rejected");
    CHECK_EQ_INT(n5_payload_from_frame(&frame, N4_BOARD_NODE_ID, "normal", &payload),
                 N5_PAYLOAD_OK, "SF1 invalid MQ2 map");
    CHECK_EQ_INT(payload.has_mq2_adc_mv, 0, "SF1 invalid MQ2 omitted");
#endif
}

int main(void)
{
    TestBoardConfigAndIdentity();
    TestIdentityIsolation();
    TestIdentityArguments();
    TestPayloadBoardIsolation();

    printf("N5-D board isolation tests (%s): %d checks, %d failures\n",
           EXPECT_NAME, g_checks, g_failures);
    if (g_failures != 0) {
        printf("N5_D_BOARD_TESTS_FAILED\n");
        return 1;
    }
    printf("N5_D_BOARD_TESTS_PASSED\n");
    return 0;
}
