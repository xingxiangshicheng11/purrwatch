/*
 * N5-H E53-SF1 buzzer TEST mode adapter (BUZZER_TEST builds only).
 *
 * - Default OFF: no code path turns the buzzer ON at boot.
 * - Serial command input uses the already-initialised debug UART (UART0,
 *   115200) RX interrupt; bytes are copied into a small lock-free ring from
 *   the ISR and parsed by a normal task. No blocking UART read is used.
 * - A separate guard task runs every 10 ms and enforces the maximum ON time
 *   even if the input task is stalled.
 * - Reuses e53_sf1_beep_init/set/get_state; does not modify the ADC driver.
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "cmsis_os2.h"

/* The application component does not inherit the SDK mconfig.h defines. */
#ifndef CONFIG_UART_SUPPORT_TX
#define CONFIG_UART_SUPPORT_TX 1
#endif
#ifndef CONFIG_UART_SUPPORT_RX
#define CONFIG_UART_SUPPORT_RX 1
#endif
#include "uart.h"

#include "e53_sf1.h"
#include "n5h_buzzer_logic.h"
#include "n5h_buzzer_test.h"

#ifndef CONFIG_DEBUG_UART
#define CONFIG_DEBUG_UART 0
#endif

#define N5H_CONSOLE_UART ((uart_bus_t)CONFIG_DEBUG_UART)
#define N5H_RX_RING_SIZE 64U
#define N5H_TASK_STACK_SIZE (1024U * 4U)
#define N5H_GUARD_TICK_MS 10U
#define N5H_INPUT_TICK_MS 10U
#define N5H_LINE_TIMEOUT_MS 2000U

static int BuzzerSetOn(int on);

static osMutexId_t g_lock = NULL;
static n5h_buzzer_state_t g_state;
static const n5h_buzzer_io_t g_io = { BuzzerSetOn };
static int g_started = 0;

static volatile uint8_t g_rx_ring[N5H_RX_RING_SIZE];
static volatile uint32_t g_rx_head = 0U;
static volatile uint32_t g_rx_tail = 0U;
static volatile uint32_t g_rx_overruns = 0U;
static volatile uint32_t g_rx_errors = 0U;

static uint32_t TaskNowMs(void)
{
    uint32_t freq = osKernelGetTickFreq();
    uint32_t tick;

    if (freq == 0U) {
        freq = 100U;
    }
    tick = osKernelGetTickCount();
    return (uint32_t)(((uint64_t)tick * 1000ULL) / (uint64_t)freq);
}

static void TaskDelayMs(uint32_t ms)
{
    uint32_t freq = osKernelGetTickFreq();
    uint32_t ticks;

    if (freq == 0U) {
        freq = 100U;
    }
    ticks = (uint32_t)(((uint64_t)ms * (uint64_t)freq + 999ULL) / 1000ULL);
    if (ticks == 0U) {
        ticks = 1U;
    }
    (void)osDelay(ticks);
}

static int BuzzerSetOn(int on)
{
    e53_sf1_status_t status;

    status = e53_sf1_beep_set(on ? E53_SF1_BEEP_ON : E53_SF1_BEEP_OFF);
    return (status == E53_SF1_OK) ? 0 : -1;
}

static void UartRxCallback(const void *buffer, uint16_t length, bool error)
{
    const uint8_t *data = (const uint8_t *)buffer;
    uint16_t i;

    if (error || data == NULL) {
        g_rx_errors++;
        return;
    }
    for (i = 0U; i < length; i++) {
        uint32_t next = (g_rx_head + 1U) % N5H_RX_RING_SIZE;
        if (next == g_rx_tail) {
            g_rx_overruns++;
            break;
        }
        g_rx_ring[g_rx_head] = data[i];
        g_rx_head = next;
    }
}

static int RingPop(uint8_t *out)
{
    if (g_rx_tail == g_rx_head) {
        return 0;
    }
    *out = g_rx_ring[g_rx_tail];
    g_rx_tail = (g_rx_tail + 1U) % N5H_RX_RING_SIZE;
    return 1;
}

static void RingClear(void)
{
    g_rx_tail = g_rx_head;
}

static void LogEvent(n5h_buzzer_event_t event, uint32_t now_ms, const n5h_buzzer_state_t *state)
{
    switch (event) {
        case N5H_EVENT_TRIGGERED:
            printf("[BUZZER_TEST] TRIGGERED count=%u duration_ms=%u beep=ON\n",
                   (unsigned int)state->trigger_count,
                   (unsigned long)state->on_duration_ms);
            break;
        case N5H_EVENT_AUTO_OFF:
            printf("[BUZZER_TEST] AUTO_OFF elapsed_ms=%lu beep=OFF\n",
                   (unsigned long)(now_ms - state->on_started_ms));
            break;
        case N5H_EVENT_ACTIVE_OFF:
            printf("[BUZZER_TEST] ACTIVE_OFF elapsed_ms=%lu beep=OFF\n",
                   (unsigned long)(now_ms - state->on_started_ms));
            break;
        case N5H_EVENT_ALREADY_OFF:
            printf("[BUZZER_TEST] OFF beep=OFF\n");
            break;
        case N5H_EVENT_REJECTED_NOT_READY:
            printf("[BUZZER_TEST] REJECTED_NOT_READY beep=OFF\n");
            break;
        case N5H_EVENT_REJECTED_ALREADY_ON:
            printf("[BUZZER_TEST] REJECTED_ALREADY_ON beep=ON\n");
            break;
        case N5H_EVENT_REJECTED_INTERVAL:
            printf("[BUZZER_TEST] REJECTED_INTERVAL beep=OFF\n");
            break;
        case N5H_EVENT_REJECTED_LIMIT:
            printf("[BUZZER_TEST] REJECTED_LIMIT max=%u beep=OFF\n",
                   (unsigned int)N5H_BUZZER_MAX_TRIGGERS);
            break;
        case N5H_EVENT_INVALID_CMD:
            printf("[BUZZER_TEST] INVALID_CMD beep=OFF\n");
            break;
        case N5H_EVENT_START_FAILED:
            printf("[BUZZER_TEST] START_FAILED beep=OFF\n");
            break;
        case N5H_EVENT_STOP_FAILED:
            printf("[BUZZER_TEST] STOP_FAILED count=%lu beep=UNKNOWN\n",
                   (unsigned long)state->stop_fail_count);
            break;
        case N5H_EVENT_STOP_RECOVERED:
            printf("[BUZZER_TEST] STOP_RECOVERED beep=OFF\n");
            break;
        case N5H_EVENT_NONE:
        default:
            break;
    }
}

static void GuardTask(void *argument)
{
    (void)argument;
    for (;;) {
        uint32_t now = TaskNowMs();
        e53_sf1_beep_state_t drv_state = E53_SF1_BEEP_OFF;
        n5h_buzzer_event_t event = N5H_EVENT_NONE;
        n5h_buzzer_state_t snapshot;
        int armed_now = 0;

        if (e53_sf1_beep_get_state(&drv_state) == E53_SF1_OK) {
            if (g_lock != NULL && osMutexAcquire(g_lock, osWaitForever) == osOK) {
                if (g_state.ready == 0U) {
                    if (drv_state == E53_SF1_BEEP_ON) {
                        (void)BuzzerSetOn(0);
                    }
                    n5h_buzzer_set_ready(&g_state, 1);
                    armed_now = 1;
                }
                event = n5h_buzzer_tick(&g_state, &g_io, now);
                snapshot = g_state;
                (void)osMutexRelease(g_lock);
            }
        }
        if (armed_now != 0) {
            printf("[BUZZER_TEST] ARMED max_on_ms=%u max_triggers=%u min_interval_ms=%u\n",
                   (unsigned int)N5H_BUZZER_MAX_ON_MS,
                   (unsigned int)N5H_BUZZER_MAX_TRIGGERS,
                   (unsigned int)N5H_BUZZER_MIN_INTERVAL_MS);
        }
        if (event == N5H_EVENT_STOP_FAILED) {
            if (snapshot.stop_fail_count <= 1U || (snapshot.stop_fail_count % 100U) == 0U) {
                LogEvent(event, now, &snapshot);
            }
        } else if (event != N5H_EVENT_NONE) {
            LogEvent(event, now, &snapshot);
        }
        TaskDelayMs(N5H_GUARD_TICK_MS);
    }
}

static void ForceOffFromInput(const char *reason, uint32_t now_ms)
{
    n5h_buzzer_event_t event;

    if (g_lock == NULL) {
        return;
    }
    if (osMutexAcquire(g_lock, osWaitForever) != osOK) {
        return;
    }
    event = n5h_buzzer_force_off(&g_state, &g_io, now_ms);
    (void)osMutexRelease(g_lock);
    printf("[BUZZER_TEST] %s -> FORCE_OFF event=%s beep=OFF\n",
           reason, n5h_buzzer_event_name(event));
}

static void InputTask(void *argument)
{
    char line[N5H_BUZZER_LINE_MAX + 1U];
    uint32_t pos = 0U;
    int overflow = 0;
    uint32_t last_rx_ms = 0U;
    int has_partial = 0;
    uint32_t seen_overruns = 0U;
    uint32_t seen_errors = 0U;

    (void)argument;
    for (;;) {
        uint32_t now = TaskNowMs();
        uint32_t overruns = g_rx_overruns;
        uint32_t errors = g_rx_errors;
        uint8_t byte = 0U;

        if (overruns != seen_overruns || errors != seen_errors) {
            seen_overruns = overruns;
            seen_errors = errors;
            pos = 0U;
            overflow = 0;
            has_partial = 0;
            RingClear();
            ForceOffFromInput("RX_OVERFLOW_OR_ERROR", now);
        }
        while (RingPop(&byte) != 0) {
            char c = (char)byte;
            last_rx_ms = now;
            has_partial = 1;
            if (c == '\r' || c == '\n') {
                if (overflow != 0) {
                    pos = 0U;
                    overflow = 0;
                    has_partial = 0;
                    ForceOffFromInput("INPUT_TOO_LONG", now);
                    continue;
                }
                line[pos] = '\0';
                if (pos > 0U) {
                    n5h_buzzer_event_t event;
                    n5h_buzzer_state_t snapshot;
                    if (g_lock != NULL && osMutexAcquire(g_lock, osWaitForever) == osOK) {
                        event = n5h_buzzer_handle_command(&g_state, &g_io, line, now);
                        snapshot = g_state;
                        (void)osMutexRelease(g_lock);
                        if (event != N5H_EVENT_NONE) {
                            LogEvent(event, now, &snapshot);
                        }
                    }
                }
                pos = 0U;
                has_partial = 0;
                continue;
            }
            if (c >= 32 && c <= 126) {
                if (pos < N5H_BUZZER_LINE_MAX) {
                    line[pos++] = c;
                } else {
                    overflow = 1;
                }
            } else {
                overflow = 1;
            }
        }
        if (has_partial != 0 && (uint32_t)(now - last_rx_ms) >= N5H_LINE_TIMEOUT_MS) {
            pos = 0U;
            overflow = 0;
            has_partial = 0;
            ForceOffFromInput("INPUT_TIMEOUT", now);
        }
        TaskDelayMs(N5H_INPUT_TICK_MS);
    }
}

int n5h_buzzer_test_start(void)
{
    osThreadAttr_t attr;
    osThreadId_t guard;
    osThreadId_t input;
    errcode_t uart_rc;

    if (g_started != 0) {
        return 0;
    }
    g_lock = osMutexNew(NULL);
    if (g_lock == NULL) {
        printf("[BUZZER_TEST] mutex create failed; test disabled beep=OFF\n");
        return -1;
    }
    n5h_buzzer_init(&g_state);
    g_rx_head = 0U;
    g_rx_tail = 0U;
    g_rx_overruns = 0U;
    g_rx_errors = 0U;

    uart_rc = uapi_uart_register_rx_callback(
        N5H_CONSOLE_UART, UART_RX_CONDITION_FULL_OR_SUFFICIENT_DATA_OR_IDLE,
        1U, UartRxCallback);
    if (uart_rc != ERRCODE_SUCC) {
        printf("[BUZZER_TEST] UART RX callback failed (%d); test disabled beep=OFF\n", (int)uart_rc);
        return -1;
    }

    memset(&attr, 0, sizeof(attr));
    attr.name = "BuzzerGuard";
    attr.attr_bits = 0U;
    attr.stack_size = N5H_TASK_STACK_SIZE;
    attr.priority = osPriorityNormal;
    guard = osThreadNew((osThreadFunc_t)GuardTask, NULL, &attr);
    if (guard == NULL) {
        printf("[BUZZER_TEST] guard task create failed; test disabled beep=OFF\n");
        return -1;
    }

    memset(&attr, 0, sizeof(attr));
    attr.name = "BuzzerInput";
    attr.attr_bits = 0U;
    attr.stack_size = N5H_TASK_STACK_SIZE;
    attr.priority = osPriorityNormal;
    input = osThreadNew((osThreadFunc_t)InputTask, NULL, &attr);
    if (input == NULL) {
        printf("[BUZZER_TEST] input task create failed; test disabled beep=OFF\n");
        return -1;
    }
    g_started = 1;
    printf("[BUZZER_TEST] mode enabled command=BUZZER_TEST [ms] off=BUZZER_OFF max_on_ms=%u max_triggers=%u interval_ms=%u\n",
           (unsigned int)N5H_BUZZER_MAX_ON_MS,
           (unsigned int)N5H_BUZZER_MAX_TRIGGERS,
           (unsigned int)N5H_BUZZER_MIN_INTERVAL_MS);
    return 0;
}
