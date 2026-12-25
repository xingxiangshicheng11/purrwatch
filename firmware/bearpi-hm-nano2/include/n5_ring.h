/*
 * N5-B bounded fixed-capacity ring buffer for N4 sensor frames.
 *
 * - No dynamic allocation.
 * - No blocking wait / no OS or network dependency.
 * - Stores full pw_sensor_frame_t values by copy; never stores pointers to
 *   caller stack variables.
 * - Overflow policy: DROP NEWEST. When full, the incoming frame is rejected,
 *   existing queued frames are preserved, and the cumulative dropped counter
 *   is incremented.
 * - Concurrency policy: this module has no internal lock or critical section.
 *   It is intended for one sensor producer and one network consumer; in N5-C
 *   the caller MUST serialize each n5_ring_push()/n5_ring_pop()/n5_ring_reset()
 *   call with a short critical section or mutex because head/tail/count fields
 *   are shared between tasks. The host-side module itself remains dependency
 *   free.
 */
#ifndef N5_RING_H
#define N5_RING_H

#include <stdint.h>

#include "sensor_frame.h"

#ifndef N5_RING_CAPACITY
#define N5_RING_CAPACITY 16U
#endif

#if (N5_RING_CAPACITY < 16U) || (N5_RING_CAPACITY > 32U)
#error "N5_RING_CAPACITY must be between 16 and 32 frames"
#endif

typedef enum {
    N5_RING_OK = 0,
    N5_RING_FULL = 1,
    N5_RING_EMPTY = 2,
    N5_RING_ERR_ARGUMENT = -1
} n5_ring_status_t;

typedef struct {
    pw_sensor_frame_t frames[N5_RING_CAPACITY];
    uint32_t head;    /* index of next write slot */
    uint32_t tail;    /* index of next read slot */
    uint32_t count;   /* number of queued frames */
    uint32_t dropped; /* cumulative push rejections caused by a full queue */
} n5_ring_t;

/* Initialise/reset buffer and statistics. NULL returns ERR_ARGUMENT. */
n5_ring_status_t n5_ring_init(n5_ring_t *ring);
n5_ring_status_t n5_ring_reset(n5_ring_t *ring);

/*
 * Copy *frame into the queue.
 * Returns OK on success, FULL when full (frame rejected, dropped++), or
 * ERR_ARGUMENT for NULL pointers.
 */
n5_ring_status_t n5_ring_push(n5_ring_t *ring, const pw_sensor_frame_t *frame);

/*
 * Copy the oldest queued frame into *out.
 * Returns OK on success, EMPTY when empty (*out is left untouched), or
 * ERR_ARGUMENT for NULL pointers.
 */
n5_ring_status_t n5_ring_pop(n5_ring_t *ring, pw_sensor_frame_t *out);

int n5_ring_is_empty(const n5_ring_t *ring);
int n5_ring_is_full(const n5_ring_t *ring);
uint32_t n5_ring_count(const n5_ring_t *ring);
uint32_t n5_ring_dropped(const n5_ring_t *ring);
uint32_t n5_ring_capacity(void);

#endif /* N5_RING_H */
