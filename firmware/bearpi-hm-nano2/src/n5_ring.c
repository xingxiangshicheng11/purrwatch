#include <stddef.h>
#include <string.h>

#include "n5_ring.h"

n5_ring_status_t n5_ring_init(n5_ring_t *ring)
{
    if (ring == NULL) {
        return N5_RING_ERR_ARGUMENT;
    }
    memset(ring, 0, sizeof(*ring));
    return N5_RING_OK;
}

n5_ring_status_t n5_ring_reset(n5_ring_t *ring)
{
    if (ring == NULL) {
        return N5_RING_ERR_ARGUMENT;
    }
    memset(ring, 0, sizeof(*ring));
    return N5_RING_OK;
}

n5_ring_status_t n5_ring_push(n5_ring_t *ring, const pw_sensor_frame_t *frame)
{
    if (ring == NULL || frame == NULL) {
        return N5_RING_ERR_ARGUMENT;
    }
    if (ring->count >= N5_RING_CAPACITY) {
        ring->dropped++;
        return N5_RING_FULL;
    }
    ring->frames[ring->head] = *frame;
    ring->head++;
    if (ring->head >= N5_RING_CAPACITY) {
        ring->head = 0U;
    }
    ring->count++;
    return N5_RING_OK;
}

n5_ring_status_t n5_ring_pop(n5_ring_t *ring, pw_sensor_frame_t *out)
{
    if (ring == NULL || out == NULL) {
        return N5_RING_ERR_ARGUMENT;
    }
    if (ring->count == 0U) {
        return N5_RING_EMPTY;
    }
    *out = ring->frames[ring->tail];
    ring->tail++;
    if (ring->tail >= N5_RING_CAPACITY) {
        ring->tail = 0U;
    }
    ring->count--;
    return N5_RING_OK;
}

int n5_ring_is_empty(const n5_ring_t *ring)
{
    if (ring == NULL) {
        return 1;
    }
    return (ring->count == 0U) ? 1 : 0;
}

int n5_ring_is_full(const n5_ring_t *ring)
{
    if (ring == NULL) {
        return 0;
    }
    return (ring->count >= N5_RING_CAPACITY) ? 1 : 0;
}

uint32_t n5_ring_count(const n5_ring_t *ring)
{
    if (ring == NULL) {
        return 0U;
    }
    return ring->count;
}

uint32_t n5_ring_dropped(const n5_ring_t *ring)
{
    if (ring == NULL) {
        return 0U;
    }
    return ring->dropped;
}

uint32_t n5_ring_capacity(void)
{
    return N5_RING_CAPACITY;
}
