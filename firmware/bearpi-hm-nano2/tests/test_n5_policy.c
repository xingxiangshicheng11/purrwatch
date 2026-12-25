/*
 * Host-only tests for N5-C pure network policy helpers (bounded backoff and
 * wrap-safe deadline checks). No SDK/Wi-Fi/MQTT dependency.
 */
#include <stdint.h>
#include <stdio.h>

#include "n5_policy.h"

static int g_checks = 0;
static int g_failures = 0;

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

int main(void)
{
    CHECK_EQ_INT(N5_NET_BACKOFF_MIN_MS, 2000, "backoff min 2000ms");
    CHECK_EQ_INT(N5_NET_BACKOFF_MAX_MS, 30000, "backoff max 30000ms");

    CHECK_EQ_INT(n5_policy_next_backoff_ms(0U), 2000, "backoff 0 -> min");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(1000U), 2000, "backoff below min -> min");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(1999U), 2000, "backoff 1999 -> min");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(2000U), 4000, "backoff 2s -> 4s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(4000U), 8000, "backoff 4s -> 8s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(8000U), 16000, "backoff 8s -> 16s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(15000U), 30000, "backoff 15s -> 30s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(15001U), 30000, "backoff >15s -> 30s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(16000U), 30000, "backoff 16s -> 30s");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(30000U), 30000, "backoff max stays max");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(50000U), 30000, "backoff above max clamps");
    CHECK_EQ_INT(n5_policy_next_backoff_ms(0xFFFFFFFFU), 30000, "backoff huge clamps");

    CHECK_EQ_INT(n5_policy_time_reached(1000U, 1000U), 1, "deadline equal is reached");
    CHECK_EQ_INT(n5_policy_time_reached(1001U, 1000U), 1, "deadline past is reached");
    CHECK_EQ_INT(n5_policy_time_reached(999U, 1000U), 0, "deadline future not reached");
    CHECK_EQ_INT(n5_policy_time_reached(0U, 0U), 1, "zero deadline reached");
    CHECK_EQ_INT(n5_policy_time_reached(0xFFFFFF00U, 0x00000100U), 0, "wrap: now before deadline");
    CHECK_EQ_INT(n5_policy_time_reached(0xFFFFFFF0U, 10U), 0, "wrap: near max before deadline");
    CHECK_EQ_INT(n5_policy_time_reached(11U, 0xFFFFFFF0U), 1, "wrap: now after wrapped deadline");
    CHECK_EQ_INT(n5_policy_time_reached(0xFFFFFFF0U, 0xFFFFFFF0U), 1, "wrap: equal reached");

    printf("N5-C policy host tests: %d checks, %d failures\n", g_checks, g_failures);
    if (g_failures != 0) {
        printf("N5_C_POLICY_TESTS_FAILED\n");
        return 1;
    }
    printf("N5_C_POLICY_TESTS_PASSED\n");
    return 0;
}
