/*
 * Minimal E53-IS1 PIR (human/heat motion) driver for BearPi-HM Nano 2.
 *
 * D_OUT is wired to GPIO10 (verified against SDK E53_IS1 examples), configured
 * as a plain GPIO input with internal pull-up. The output is active high:
 * high level means MOTION, low level means IDLE. The driver does not configure
 * the E53-IS1 buzzer or GPIO interrupts.
 */
#ifndef IS1_PIR_H
#define IS1_PIR_H

typedef enum {
    IS1_PIR_OK = 0,
    IS1_PIR_ERR_ARGUMENT = -1,
    IS1_PIR_ERR_INIT = -2,
    IS1_PIR_ERR_READ = -3
} is1_pir_status_t;

typedef enum {
    IS1_PIR_LEVEL_IDLE = 0,
    IS1_PIR_LEVEL_MOTION = 1
} is1_pir_level_t;

/* Configure GPIO10 as GPIO input with internal pull-up. */
is1_pir_status_t is1_pir_init(void);

/*
 * Read the current PIR output level. A failed GPIO read is reported as an
 * error and never returns IDLE or MOTION. *level is only written on success.
 */
is1_pir_status_t is1_pir_read(is1_pir_level_t *level);

/* Stable ASCII status label for serial logs. */
const char *is1_pir_status_name(is1_pir_status_t status);

#endif /* IS1_PIR_H */
