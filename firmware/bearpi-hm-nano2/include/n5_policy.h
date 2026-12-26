/*
 * N5-C pure network retry/timing policy helpers.
 *
 * These functions contain no SDK, Wi-Fi or MQTT dependency so the bounded
 * backoff and wrap-safe deadline logic can be host-tested.
 */
#ifndef N5_POLICY_H
#define N5_POLICY_H

#include <stdint.h>

#define N5_NET_BACKOFF_MIN_MS 2000U
#define N5_NET_BACKOFF_MAX_MS 30000U

/*
 * Return the next bounded exponential backoff in milliseconds:
 *   < min -> min, min -> min*2, ... capped at max.
 * Example: 2000 -> 4000 -> 8000 -> 16000 -> 30000 -> 30000.
 */
uint32_t n5_policy_next_backoff_ms(uint32_t current_ms);

/* Wrap-safe "now has reached deadline" check for uint32_t uptime values. */
int n5_policy_time_reached(uint32_t now_ms, uint32_t deadline_ms);

#endif /* N5_POLICY_H */
