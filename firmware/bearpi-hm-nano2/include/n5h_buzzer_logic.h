/*
 * N5-H buzzer test safety policy (pure C, no SDK dependency).
 *
 * This module implements the bounded command parser and state machine for the
 * E53-SF1 buzzer TEST firmware only. Normal N4/N5 builds do not compile this
 * module and never call e53_sf1_beep_set(ON).
 *
 * Safety rules enforced here:
 *   - Default OFF; no automatic trigger from boot, ADC or timers.
 *   - Only BUZZER_TEST / BUZZER_TEST <ms> can turn the buzzer ON.
 *   - Hard maximum ON duration is 900 ms (below the 1 s task limit to leave
 *     scheduling/logging margin); values outside 50..900 ms are rejected.
 *   - Maximum 3 accepted triggers per boot.
 *   - At least 2000 ms between the previous successful OFF and a new trigger.
 *   - BUZZER_OFF, invalid input, line overflow and timeout all force OFF.
 *   - OFF is driven by calling IoTPwmStop through the injected set_on callback;
 *     if the call fails the controller keeps retrying on every tick.
 */
#ifndef N5H_BUZZER_LOGIC_H
#define N5H_BUZZER_LOGIC_H

#include <stdint.h>

#define N5H_BUZZER_MAX_ON_MS 900U
#define N5H_BUZZER_MIN_ON_MS 50U
#define N5H_BUZZER_DEFAULT_ON_MS 500U
#define N5H_BUZZER_MIN_INTERVAL_MS 2000U
#define N5H_BUZZER_MAX_TRIGGERS 3U
#define N5H_BUZZER_LINE_MAX 40U

typedef enum {
    N5H_CMD_NONE = 0,
    N5H_CMD_TEST,
    N5H_CMD_OFF,
    N5H_CMD_INVALID
} n5h_buzzer_cmd_t;

typedef struct {
    n5h_buzzer_cmd_t cmd;
    uint32_t duration_ms;
} n5h_buzzer_parse_result_t;

typedef enum {
    N5H_EVENT_NONE = 0,
    N5H_EVENT_TRIGGERED,
    N5H_EVENT_AUTO_OFF,
    N5H_EVENT_ACTIVE_OFF,
    N5H_EVENT_ALREADY_OFF,
    N5H_EVENT_REJECTED_NOT_READY,
    N5H_EVENT_REJECTED_ALREADY_ON,
    N5H_EVENT_REJECTED_INTERVAL,
    N5H_EVENT_REJECTED_LIMIT,
    N5H_EVENT_INVALID_CMD,
    N5H_EVENT_START_FAILED,
    N5H_EVENT_STOP_FAILED,
    N5H_EVENT_STOP_RECOVERED
} n5h_buzzer_event_t;

/* Returns 0 on success, non-zero on driver failure. */
typedef int (*n5h_buzzer_set_fn)(int on);

typedef struct {
    n5h_buzzer_set_fn set_on;
} n5h_buzzer_io_t;

typedef struct {
    uint8_t ready;
    uint8_t on;
    uint8_t stop_pending;
    uint8_t pending_auto;
    uint8_t has_last_off;
    uint8_t trigger_count;
    uint32_t on_started_ms;
    uint32_t on_duration_ms;
    uint32_t last_off_ms;
    uint32_t stop_fail_count;
} n5h_buzzer_state_t;

void n5h_buzzer_init(n5h_buzzer_state_t *state);
void n5h_buzzer_set_ready(n5h_buzzer_state_t *state, int ready);
n5h_buzzer_parse_result_t n5h_buzzer_parse_line(const char *line);

/*
 * Process one complete serial line at monotonic now_ms. The caller must
 * serialize calls to the same state (the firmware adapter uses a mutex).
 */
n5h_buzzer_event_t n5h_buzzer_handle_command(n5h_buzzer_state_t *state,
                                             const n5h_buzzer_io_t *io,
                                             const char *line,
                                             uint32_t now_ms);

/* Periodic guard: auto-OFF at the duration deadline and OFF retry. */
n5h_buzzer_event_t n5h_buzzer_tick(n5h_buzzer_state_t *state,
                                   const n5h_buzzer_io_t *io,
                                   uint32_t now_ms);

/* Fail-safe forced OFF (invalid input, RX overflow, explicit shutdown). */
n5h_buzzer_event_t n5h_buzzer_force_off(n5h_buzzer_state_t *state,
                                        const n5h_buzzer_io_t *io,
                                        uint32_t now_ms);

const char *n5h_buzzer_event_name(n5h_buzzer_event_t event);

#endif /* N5H_BUZZER_LOGIC_H */
