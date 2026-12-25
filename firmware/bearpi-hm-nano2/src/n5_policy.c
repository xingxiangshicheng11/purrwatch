#include "n5_policy.h"

uint32_t n5_policy_next_backoff_ms(uint32_t current_ms)
{
    if (current_ms < N5_NET_BACKOFF_MIN_MS) {
        return N5_NET_BACKOFF_MIN_MS;
    }
    if (current_ms >= N5_NET_BACKOFF_MAX_MS) {
        return N5_NET_BACKOFF_MAX_MS;
    }
    if (current_ms > (N5_NET_BACKOFF_MAX_MS / 2U)) {
        return N5_NET_BACKOFF_MAX_MS;
    }
    return current_ms * 2U;
}

int n5_policy_time_reached(uint32_t now_ms, uint32_t deadline_ms)
{
    return ((int32_t)(now_ms - deadline_ms) >= 0) ? 1 : 0;
}
