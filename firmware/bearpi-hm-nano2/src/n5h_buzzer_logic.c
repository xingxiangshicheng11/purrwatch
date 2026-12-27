#include <stddef.h>
#include <string.h>

#include "n5h_buzzer_logic.h"

static int IsSpace(char c)
{
    return (c == ' ' || c == '\t' || c == '\r' || c == '\n') ? 1 : 0;
}

static int IsDigit(char c)
{
    return (c >= '0' && c <= '9') ? 1 : 0;
}

static n5h_buzzer_parse_result_t ParseResult(n5h_buzzer_cmd_t cmd, uint32_t duration)
{
    n5h_buzzer_parse_result_t result;

    result.cmd = cmd;
    result.duration_ms = duration;
    return result;
}

static n5h_buzzer_parse_result_t ParseInvalid(void)
{
    return ParseResult(N5H_CMD_INVALID, 0U);
}

n5h_buzzer_parse_result_t n5h_buzzer_parse_line(const char *line)
{
    char trimmed[N5H_BUZZER_LINE_MAX + 1U];
    size_t start = 0U;
    size_t end;
    size_t len;
    size_t i;
    uint32_t value = 0U;
    int have_value = 0;
    const char *test_cmd = "BUZZER_TEST";
    const char *off_cmd = "BUZZER_OFF";

    if (line == NULL) {
        return ParseResult(N5H_CMD_NONE, 0U);
    }
    len = strlen(line);
    if (len > (size_t)(N5H_BUZZER_LINE_MAX * 4U)) {
        return ParseInvalid();
    }
    while (start < len && IsSpace(line[start])) {
        start++;
    }
    end = len;
    while (end > start && IsSpace(line[end - 1U])) {
        end--;
    }
    len = end - start;
    if (len == 0U) {
        return ParseResult(N5H_CMD_NONE, 0U);
    }
    if (len > (size_t)N5H_BUZZER_LINE_MAX) {
        return ParseInvalid();
    }
    memcpy(trimmed, &line[start], len);
    trimmed[len] = '\0';

    if (len == strlen(off_cmd) && memcmp(trimmed, off_cmd, len) == 0) {
        return ParseResult(N5H_CMD_OFF, 0U);
    }
    if (len < strlen(test_cmd) || memcmp(trimmed, test_cmd, strlen(test_cmd)) != 0) {
        return ParseInvalid();
    }
    if (len == strlen(test_cmd)) {
        return ParseResult(N5H_CMD_TEST, N5H_BUZZER_DEFAULT_ON_MS);
    }
    if (trimmed[strlen(test_cmd)] != ' ' && trimmed[strlen(test_cmd)] != '\t') {
        return ParseInvalid();
    }
    i = strlen(test_cmd);
    while (i < len && (trimmed[i] == ' ' || trimmed[i] == '\t')) {
        i++;
    }
    if (i >= len) {
        return ParseResult(N5H_CMD_TEST, N5H_BUZZER_DEFAULT_ON_MS);
    }
    for (; i < len; i++) {
        uint32_t digit;
        if (!IsDigit(trimmed[i])) {
            return ParseInvalid();
        }
        digit = (uint32_t)(trimmed[i] - '0');
        if (value > 100000U) {
            return ParseInvalid();
        }
        value = value * 10U + digit;
        have_value = 1;
    }
    if (!have_value || value < N5H_BUZZER_MIN_ON_MS || value > N5H_BUZZER_MAX_ON_MS) {
        return ParseInvalid();
    }
    return ParseResult(N5H_CMD_TEST, value);
}

void n5h_buzzer_init(n5h_buzzer_state_t *state)
{
    if (state != NULL) {
        memset(state, 0, sizeof(*state));
    }
}

void n5h_buzzer_set_ready(n5h_buzzer_state_t *state, int ready)
{
    if (state != NULL) {
        state->ready = (ready != 0) ? 1U : 0U;
    }
}

static n5h_buzzer_event_t StopWithReason(n5h_buzzer_state_t *state,
                                         const n5h_buzzer_io_t *io,
                                         uint32_t now_ms,
                                         int auto_off)
{
    if (state == NULL || io == NULL || io->set_on == NULL) {
        return N5H_EVENT_STOP_FAILED;
    }
    if (io->set_on(0) == 0) {
        int was_pending = state->stop_pending;
        state->on = 0U;
        state->stop_pending = 0U;
        state->pending_auto = 0U;
        state->has_last_off = 1U;
        state->last_off_ms = now_ms;
        if (was_pending) {
            return N5H_EVENT_STOP_RECOVERED;
        }
        return (auto_off != 0) ? N5H_EVENT_AUTO_OFF : N5H_EVENT_ACTIVE_OFF;
    }
    state->on = 1U;
    state->stop_pending = 1U;
    state->pending_auto = (auto_off != 0) ? 1U : 0U;
    state->stop_fail_count++;
    return N5H_EVENT_STOP_FAILED;
}

static n5h_buzzer_event_t FinishForInvalid(n5h_buzzer_state_t *state,
                                           const n5h_buzzer_io_t *io,
                                           uint32_t now_ms)
{
    n5h_buzzer_event_t event;

    if (state == NULL) {
        return N5H_EVENT_NONE;
    }
    if (state->on != 0U || state->stop_pending != 0U) {
        event = StopWithReason(state, io, now_ms, 0);
        if (event == N5H_EVENT_STOP_FAILED) {
            return N5H_EVENT_STOP_FAILED;
        }
    }
    return N5H_EVENT_INVALID_CMD;
}

n5h_buzzer_event_t n5h_buzzer_handle_command(n5h_buzzer_state_t *state,
                                             const n5h_buzzer_io_t *io,
                                             const char *line,
                                             uint32_t now_ms)
{
    n5h_buzzer_parse_result_t parsed;

    if (state == NULL || io == NULL || io->set_on == NULL) {
        return N5H_EVENT_NONE;
    }
    parsed = n5h_buzzer_parse_line(line);
    if (parsed.cmd == N5H_CMD_NONE) {
        return N5H_EVENT_NONE;
    }
    if (parsed.cmd == N5H_CMD_INVALID) {
        return FinishForInvalid(state, io, now_ms);
    }
    if (parsed.cmd == N5H_CMD_OFF) {
        if (state->ready == 0U) {
            return N5H_EVENT_ALREADY_OFF;
        }
        if (state->on == 0U && state->stop_pending == 0U) {
            if (io->set_on(0) != 0) {
                state->on = 1U;
                state->stop_pending = 1U;
                state->pending_auto = 0U;
                state->stop_fail_count++;
                return N5H_EVENT_STOP_FAILED;
            }
            return N5H_EVENT_ALREADY_OFF;
        }
        return StopWithReason(state, io, now_ms, 0);
    }

    /* N5H_CMD_TEST */
    if (state->ready == 0U) {
        return N5H_EVENT_REJECTED_NOT_READY;
    }
    if (state->on != 0U || state->stop_pending != 0U) {
        return N5H_EVENT_REJECTED_ALREADY_ON;
    }
    if (state->trigger_count >= N5H_BUZZER_MAX_TRIGGERS) {
        return N5H_EVENT_REJECTED_LIMIT;
    }
    if (state->has_last_off != 0U &&
        (uint32_t)(now_ms - state->last_off_ms) < N5H_BUZZER_MIN_INTERVAL_MS) {
        return N5H_EVENT_REJECTED_INTERVAL;
    }
    if (io->set_on(1) != 0) {
        state->on = 0U;
        return N5H_EVENT_START_FAILED;
    }
    state->on = 1U;
    state->stop_pending = 0U;
    state->pending_auto = 0U;
    state->on_started_ms = now_ms;
    state->on_duration_ms = parsed.duration_ms;
    state->trigger_count++;
    return N5H_EVENT_TRIGGERED;
}

n5h_buzzer_event_t n5h_buzzer_tick(n5h_buzzer_state_t *state,
                                   const n5h_buzzer_io_t *io,
                                   uint32_t now_ms)
{
    if (state == NULL || io == NULL || io->set_on == NULL) {
        return N5H_EVENT_NONE;
    }
    if (state->stop_pending != 0U) {
        int auto_off = (state->pending_auto != 0U) ? 1 : 0;
        return StopWithReason(state, io, now_ms, auto_off);
    }
    if (state->on != 0U &&
        (uint32_t)(now_ms - state->on_started_ms) >= state->on_duration_ms) {
        return StopWithReason(state, io, now_ms, 1);
    }
    return N5H_EVENT_NONE;
}

n5h_buzzer_event_t n5h_buzzer_force_off(n5h_buzzer_state_t *state,
                                        const n5h_buzzer_io_t *io,
                                        uint32_t now_ms)
{
    if (state == NULL || io == NULL || io->set_on == NULL) {
        return N5H_EVENT_NONE;
    }
    return StopWithReason(state, io, now_ms, 0);
}

const char *n5h_buzzer_event_name(n5h_buzzer_event_t event)
{
    switch (event) {
        case N5H_EVENT_TRIGGERED:
            return "TRIGGERED";
        case N5H_EVENT_AUTO_OFF:
            return "AUTO_OFF";
        case N5H_EVENT_ACTIVE_OFF:
            return "ACTIVE_OFF";
        case N5H_EVENT_ALREADY_OFF:
            return "ALREADY_OFF";
        case N5H_EVENT_REJECTED_NOT_READY:
            return "REJECTED_NOT_READY";
        case N5H_EVENT_REJECTED_ALREADY_ON:
            return "REJECTED_ALREADY_ON";
        case N5H_EVENT_REJECTED_INTERVAL:
            return "REJECTED_INTERVAL";
        case N5H_EVENT_REJECTED_LIMIT:
            return "REJECTED_LIMIT";
        case N5H_EVENT_INVALID_CMD:
            return "INVALID_CMD";
        case N5H_EVENT_START_FAILED:
            return "START_FAILED";
        case N5H_EVENT_STOP_FAILED:
            return "STOP_FAILED";
        case N5H_EVENT_STOP_RECOVERED:
            return "STOP_RECOVERED";
        case N5H_EVENT_NONE:
        default:
            return "NONE";
    }
}
