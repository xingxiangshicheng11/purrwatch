/*
 * N5-H host-only tests for the BUZZER_TEST safety policy.
 * No SDK, GPIO, PWM, UART or RTOS dependency; uses a fake buzzer setter.
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "n5h_buzzer_logic.h"

static int g_checks = 0;
static int g_failures = 0;
static int g_mock_on = 0;
static int g_mock_fail_start = 0;
static int g_mock_fail_stop_remaining = 0;
static int g_mock_set_calls = 0;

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
        printf("FAIL: %s (line %d): got %ld expected %ld\n", msg, __LINE__, (long)a_, (long)e_); \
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

static int MockSetOn(int on)
{
    g_mock_set_calls++;
    if (on != 0 && g_mock_fail_start != 0) {
        return -1;
    }
    if (on == 0 && g_mock_fail_stop_remaining > 0) {
        g_mock_fail_stop_remaining--;
        return -1;
    }
    g_mock_on = (on != 0) ? 1 : 0;
    return 0;
}

static void ResetMock(void)
{
    g_mock_on = 0;
    g_mock_fail_start = 0;
    g_mock_fail_stop_remaining = 0;
    g_mock_set_calls = 0;
}

static void InitReady(n5h_buzzer_state_t *state, n5h_buzzer_io_t *io)
{
    ResetMock();
    n5h_buzzer_init(state);
    *io = (n5h_buzzer_io_t){ MockSetOn };
    n5h_buzzer_set_ready(state, 1);
}

static void TestParserAndDefaults(void)
{
    n5h_buzzer_parse_result_t r;
    char too_long[N5H_BUZZER_LINE_MAX + 8U];

    r = n5h_buzzer_parse_line(NULL);
    CHECK_EQ_INT(r.cmd, N5H_CMD_NONE, "NULL line ignored");
    r = n5h_buzzer_parse_line("");
    CHECK_EQ_INT(r.cmd, N5H_CMD_NONE, "empty line ignored");
    r = n5h_buzzer_parse_line("  \r\n");
    CHECK_EQ_INT(r.cmd, N5H_CMD_NONE, "whitespace line ignored");

    r = n5h_buzzer_parse_line("BUZZER_OFF");
    CHECK_EQ_INT(r.cmd, N5H_CMD_OFF, "BUZZER_OFF parsed");
    r = n5h_buzzer_parse_line("  BUZZER_OFF \r\n");
    CHECK_EQ_INT(r.cmd, N5H_CMD_OFF, "BUZZER_OFF trimmed");

    r = n5h_buzzer_parse_line("BUZZER_TEST");
    CHECK_EQ_INT(r.cmd, N5H_CMD_TEST, "BUZZER_TEST default parsed");
    CHECK_EQ_INT(r.duration_ms, N5H_BUZZER_DEFAULT_ON_MS, "default duration");
    CHECK_EQ_INT(N5H_BUZZER_DEFAULT_ON_MS, 500, "default duration is 500ms");
    CHECK_TRUE(N5H_BUZZER_DEFAULT_ON_MS <= N5H_BUZZER_MAX_ON_MS, "default <= max");
    CHECK_TRUE(N5H_BUZZER_MAX_ON_MS < 1000U, "hard max < 1s with margin");

    r = n5h_buzzer_parse_line("BUZZER_TEST 50");
    CHECK_EQ_INT(r.cmd, N5H_CMD_TEST, "min 50ms accepted");
    CHECK_EQ_INT(r.duration_ms, 50, "min duration value");
    r = n5h_buzzer_parse_line("BUZZER_TEST 500");
    CHECK_EQ_INT(r.cmd, N5H_CMD_TEST, "500ms accepted");
    CHECK_EQ_INT(r.duration_ms, 500, "500ms value");
    r = n5h_buzzer_parse_line("BUZZER_TEST 900");
    CHECK_EQ_INT(r.cmd, N5H_CMD_TEST, "max 900ms accepted");
    CHECK_EQ_INT(r.duration_ms, 900, "max duration value");
    r = n5h_buzzer_parse_line("  BUZZER_TEST\t300  \r\n");
    CHECK_EQ_INT(r.cmd, N5H_CMD_TEST, "tab/space trimmed accepted");
    CHECK_EQ_INT(r.duration_ms, 300, "trimmed duration");

    r = n5h_buzzer_parse_line("BUZZER_TEST 49");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "below min rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST 901");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "above max rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST 1000");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "1000ms rejected by safety margin");
    r = n5h_buzzer_parse_line("BUZZER_TEST 0");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "zero duration rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST -1");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "negative duration rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST abc");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "non-numeric duration rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST 100 extra");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "extra token rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST100");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "missing separator rejected");
    r = n5h_buzzer_parse_line("BUZZER_TEST 999999999999999999999");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "overflow duration rejected");
    r = n5h_buzzer_parse_line("buzzer_test");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "lowercase command rejected");
    r = n5h_buzzer_parse_line("HELLO");
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "unknown command rejected");

    memset(too_long, 'A', sizeof(too_long));
    too_long[sizeof(too_long) - 1U] = '\0';
    r = n5h_buzzer_parse_line(too_long);
    CHECK_EQ_INT(r.cmd, N5H_CMD_INVALID, "too-long line rejected");
}

static void TestDefaultOffAndNotReady(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io = { MockSetOn };
    n5h_buzzer_event_t ev;

    ResetMock();
    n5h_buzzer_init(&state);
    CHECK_EQ_INT(state.ready, 0, "not ready after init");
    CHECK_EQ_INT(state.on, 0, "default OFF after init");
    CHECK_EQ_INT(state.trigger_count, 0, "zero triggers after init");
    CHECK_EQ_INT(g_mock_on, 0, "mock not ON after init");
    CHECK_EQ_INT(g_mock_set_calls, 0, "init does not drive hardware");

    ev = n5h_buzzer_tick(&state, &io, 0U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "tick after init does nothing");
    CHECK_EQ_INT(g_mock_on, 0, "no auto trigger from tick");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST", 100U);
    CHECK_EQ_INT(ev, N5H_EVENT_REJECTED_NOT_READY, "trigger rejected before driver ready");
    CHECK_EQ_INT(g_mock_on, 0, "not-ready remains OFF");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_OFF", 150U);
    CHECK_EQ_INT(ev, N5H_EVENT_ALREADY_OFF, "OFF before ready is idempotent");
    CHECK_EQ_INT(g_mock_set_calls, 0, "not-ready OFF does not touch driver");

    n5h_buzzer_set_ready(&state, 1);
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 901", 200U);
    CHECK_EQ_INT(ev, N5H_EVENT_INVALID_CMD, "invalid range command rejected");
    CHECK_EQ_INT(g_mock_on, 0, "invalid command keeps OFF");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 50", 250U);
    CHECK_EQ_INT(ev, N5H_EVENT_TRIGGERED, "valid trigger after ready");
    CHECK_EQ_INT(g_mock_on, 1, "mock ON after trigger");
    CHECK_EQ_INT(state.on, 1, "state ON after trigger");
    CHECK_EQ_INT(state.trigger_count, 1, "trigger count incremented");
    CHECK_EQ_INT(state.on_duration_ms, 50, "duration stored");
    CHECK_EQ_INT(state.on_started_ms, 250, "start time stored");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_OFF", 260U);
    CHECK_EQ_INT(ev, N5H_EVENT_ACTIVE_OFF, "active OFF works");
    CHECK_EQ_INT(g_mock_on, 0, "mock OFF after active OFF");
    CHECK_EQ_INT(state.on, 0, "state OFF after active OFF");
    CHECK_EQ_INT(state.last_off_ms, 260, "last OFF timestamp recorded");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_OFF", 270U);
    CHECK_EQ_INT(ev, N5H_EVENT_ALREADY_OFF, "second OFF idempotent");
    CHECK_EQ_INT(g_mock_on, 0, "remains OFF");
    ev = n5h_buzzer_handle_command(&state, &io, "", 280U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "empty line ignored");
}

static void TestAutoCloseAndBoundary(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST", 1000U);
    CHECK_EQ_INT(ev, N5H_EVENT_TRIGGERED, "default trigger accepted");
    CHECK_EQ_INT(g_mock_on, 1, "ON after default trigger");
    CHECK_EQ_INT(state.on_duration_ms, 500, "default 500ms applied");
    ev = n5h_buzzer_tick(&state, &io, 1499U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "no OFF before deadline");
    CHECK_EQ_INT(g_mock_on, 1, "still ON before deadline");
    ev = n5h_buzzer_tick(&state, &io, 1500U);
    CHECK_EQ_INT(ev, N5H_EVENT_AUTO_OFF, "auto OFF at deadline");
    CHECK_EQ_INT(g_mock_on, 0, "mock OFF at deadline");
    CHECK_EQ_INT(state.on, 0, "state OFF at deadline");
    CHECK_EQ_INT(state.has_last_off, 1, "last OFF recorded");
    CHECK_EQ_INT(state.last_off_ms, 1500, "last OFF time exact");
    ev = n5h_buzzer_tick(&state, &io, 1501U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "tick after OFF is quiet");
    CHECK_EQ_INT(g_mock_on, 0, "remains OFF");

    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 900", 3499U);
    CHECK_EQ_INT(ev, N5H_EVENT_REJECTED_INTERVAL, "interval boundary 1999ms rejected");
    CHECK_EQ_INT(g_mock_on, 0, "interval rejection stays OFF");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 900", 3500U);
    CHECK_EQ_INT(ev, N5H_EVENT_TRIGGERED, "interval boundary 2000ms accepted");
    CHECK_EQ_INT(g_mock_on, 1, "ON at 2000ms boundary");
    CHECK_EQ_INT(state.trigger_count, 2, "second trigger counted");
    ev = n5h_buzzer_tick(&state, &io, 4399U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "max duration not closed early");
    ev = n5h_buzzer_tick(&state, &io, 4400U);
    CHECK_EQ_INT(ev, N5H_EVENT_AUTO_OFF, "900ms auto close");
    CHECK_EQ_INT(g_mock_on, 0, "OFF after 900ms");
}

static void TestMaxThreeTriggers(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST", 0U), N5H_EVENT_TRIGGERED,
                 "trigger 1 accepted");
    CHECK_EQ_INT(n5h_buzzer_tick(&state, &io, 500U), N5H_EVENT_AUTO_OFF, "trigger 1 auto off");
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 900", 2500U), N5H_EVENT_TRIGGERED,
                 "trigger 2 accepted");
    CHECK_EQ_INT(n5h_buzzer_tick(&state, &io, 3400U), N5H_EVENT_AUTO_OFF, "trigger 2 auto off");
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 50", 5400U), N5H_EVENT_TRIGGERED,
                 "trigger 3 accepted");
    CHECK_EQ_INT(n5h_buzzer_tick(&state, &io, 5450U), N5H_EVENT_AUTO_OFF, "trigger 3 auto off");
    CHECK_EQ_INT(state.trigger_count, 3, "exactly three triggers accepted");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 50", 7450U);
    CHECK_EQ_INT(ev, N5H_EVENT_REJECTED_LIMIT, "fourth trigger rejected by limit");
    CHECK_EQ_INT(g_mock_on, 0, "limit rejection stays OFF");
    CHECK_EQ_INT(state.trigger_count, 3, "trigger count stays 3");
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_OFF", 7500U), N5H_EVENT_ALREADY_OFF,
                 "OFF after limit still works");
}

static void TestRejectWhileOnAndInvalidWhileOn(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 900", 100U),
                 N5H_EVENT_TRIGGERED, "long trigger accepted");
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 200", 200U);
    CHECK_EQ_INT(ev, N5H_EVENT_REJECTED_ALREADY_ON, "retrigger while ON rejected");
    CHECK_EQ_INT(state.on_duration_ms, 900, "duration not modified while ON");
    CHECK_EQ_INT(state.trigger_count, 1, "retrigger not counted");
    CHECK_EQ_INT(g_mock_on, 1, "still ON");

    ev = n5h_buzzer_handle_command(&state, &io, "NOT_A_COMMAND", 250U);
    CHECK_EQ_INT(ev, N5H_EVENT_INVALID_CMD, "invalid command while ON returns INVALID");
    CHECK_EQ_INT(g_mock_on, 0, "invalid command fails safe to OFF");
    CHECK_EQ_INT(state.on, 0, "state OFF after invalid command");
    CHECK_EQ_INT(state.last_off_ms, 250, "invalid OFF recorded");
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 100", 2249U),
                 N5H_EVENT_REJECTED_INTERVAL, "interval after invalid OFF enforced");
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 100", 2250U),
                 N5H_EVENT_TRIGGERED, "interval after invalid OFF passes at 2s");
}

static void TestStopFailureRetry(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 500", 0U),
                 N5H_EVENT_TRIGGERED, "trigger for stop failure test");
    g_mock_fail_stop_remaining = 2;
    ev = n5h_buzzer_tick(&state, &io, 500U);
    CHECK_EQ_INT(ev, N5H_EVENT_STOP_FAILED, "first stop failure reported");
    CHECK_EQ_INT(state.on, 1, "fail-safe state still ON");
    CHECK_EQ_INT(state.stop_pending, 1, "stop pending set");
    CHECK_EQ_INT(state.stop_fail_count, 1, "stop failure count 1");
    CHECK_EQ_INT(g_mock_on, 1, "mock still ON after failure");

    ev = n5h_buzzer_tick(&state, &io, 510U);
    CHECK_EQ_INT(ev, N5H_EVENT_STOP_FAILED, "second stop failure reported");
    CHECK_EQ_INT(state.stop_fail_count, 2, "stop failure count 2");
    CHECK_EQ_INT(state.stop_pending, 1, "stop still pending");

    ev = n5h_buzzer_tick(&state, &io, 520U);
    CHECK_EQ_INT(ev, N5H_EVENT_STOP_RECOVERED, "stop recovered on retry");
    CHECK_EQ_INT(g_mock_on, 0, "mock OFF after recovered stop");
    CHECK_EQ_INT(state.on, 0, "state OFF after recovered stop");
    CHECK_EQ_INT(state.stop_pending, 0, "stop pending cleared");
    CHECK_EQ_INT(state.last_off_ms, 520, "last off updated on recovery");
    ev = n5h_buzzer_tick(&state, &io, 530U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "no more retry after recovery");
}

static void TestStartFailureAndForceOff(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    g_mock_fail_start = 1;
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 100", 100U);
    CHECK_EQ_INT(ev, N5H_EVENT_START_FAILED, "start failure reported");
    CHECK_EQ_INT(state.on, 0, "state OFF after start failure");
    CHECK_EQ_INT(state.trigger_count, 0, "failed start not counted");
    CHECK_EQ_INT(g_mock_on, 0, "mock OFF after start failure");
    g_mock_fail_start = 0;
    ev = n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 100", 150U);
    CHECK_EQ_INT(ev, N5H_EVENT_TRIGGERED, "next trigger after start failure works");
    CHECK_EQ_INT(state.trigger_count, 1, "successful trigger counted");
    ev = n5h_buzzer_force_off(&state, &io, 200U);
    CHECK_EQ_INT(ev, N5H_EVENT_ACTIVE_OFF, "force off turns off active buzzer");
    CHECK_EQ_INT(g_mock_on, 0, "mock OFF after force off");
    CHECK_EQ_INT(state.on, 0, "state OFF after force off");
    CHECK_EQ_INT(state.last_off_ms, 200, "force off records time");
}

static void TestUptimeWrap(void)
{
    n5h_buzzer_state_t state;
    n5h_buzzer_io_t io;
    n5h_buzzer_event_t ev;

    InitReady(&state, &io);
    CHECK_EQ_INT(n5h_buzzer_handle_command(&state, &io, "BUZZER_TEST 900", 0xFFFFFF00U),
                 N5H_EVENT_TRIGGERED, "trigger across uptime wrap");
    ev = n5h_buzzer_tick(&state, &io, 0x00000200U);
    CHECK_EQ_INT(ev, N5H_EVENT_NONE, "wrap delta 768ms before deadline");
    CHECK_EQ_INT(g_mock_on, 1, "still ON before wrap deadline");
    ev = n5h_buzzer_tick(&state, &io, 0x00000290U);
    CHECK_EQ_INT(ev, N5H_EVENT_AUTO_OFF, "wrap delta 912ms triggers auto OFF");
    CHECK_EQ_INT(g_mock_on, 0, "OFF after wrap deadline");
}

static void TestEventNames(void)
{
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_TRIGGERED), "TRIGGERED", "event TRIGGERED");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_AUTO_OFF), "AUTO_OFF", "event AUTO_OFF");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_ACTIVE_OFF), "ACTIVE_OFF", "event ACTIVE_OFF");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_INVALID_CMD), "INVALID_CMD", "event INVALID_CMD");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_STOP_FAILED), "STOP_FAILED", "event STOP_FAILED");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_STOP_RECOVERED), "STOP_RECOVERED", "event STOP_RECOVERED");
    CHECK_STR_EQ(n5h_buzzer_event_name(N5H_EVENT_REJECTED_LIMIT), "REJECTED_LIMIT", "event REJECTED_LIMIT");
}

int main(void)
{
    TestParserAndDefaults();
    TestDefaultOffAndNotReady();
    TestAutoCloseAndBoundary();
    TestMaxThreeTriggers();
    TestRejectWhileOnAndInvalidWhileOn();
    TestStopFailureRetry();
    TestStartFailureAndForceOff();
    TestUptimeWrap();
    TestEventNames();

    printf("N5-H buzzer safety host tests: %d checks, %d failures\n", g_checks, g_failures);
    if (g_failures != 0) {
        printf("N5_H_BUZZER_TESTS_FAILED\n");
        return 1;
    }
    printf("N5_H_BUZZER_TESTS_PASSED\n");
    return 0;
}
