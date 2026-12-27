/*
 * Minimal E53-SF1 driver for BearPi-HM Nano 2.
 *
 * MQ-2 smoke sensor : ADC Channel 5, averaged voltage result in mV (0-3600 mV).
 * Buzzer            : GPIO11 / PWM3, 50% duty at 4000 Hz.
 *
 * The ADC API is blocking and must only be called from task context. This
 * driver does not convert readings to ppm, does not calibrate the sensor and
 * does not implement any automatic alarm rule.
 */
#ifndef E53_SF1_H
#define E53_SF1_H

#include <stdint.h>

#define E53_SF1_ADC_MAX_MV 3600U

typedef enum {
    E53_SF1_OK = 0,
    E53_SF1_ERR_ARGUMENT = -1,
    E53_SF1_ERR_ADC_READ = -2,
    E53_SF1_ERR_PWM_INIT = -3,
    E53_SF1_ERR_PWM_START = -4,
    E53_SF1_ERR_PWM_STOP = -5,
    E53_SF1_ERR_ADC_RANGE = -6,
    E53_SF1_ERR_NOT_INIT = -7
} e53_sf1_status_t;

typedef enum {
    E53_SF1_BEEP_OFF = 0,
    E53_SF1_BEEP_ON = 1
} e53_sf1_beep_state_t;

typedef struct {
    /*
     * IoTAdcRead() on this WS63 board HAL already returns an averaged voltage
     * in millivolts, not a raw ADC code. Valid range is 0-3600 mV.
     */
    uint32_t adc_mv;
} e53_sf1_adc_sample_t;

/*
 * Read MQ-2 from ADC Channel 5. *sample is only written on success. Call only
 * from task context, never from an ISR. No ppm conversion is performed.
 */
e53_sf1_status_t e53_sf1_read_adc(e53_sf1_adc_sample_t *sample);

/*
 * Configure GPIO11 as PWM3 output and initialise PWM3. The buzzer is left in
 * the OFF state after successful initialisation. Repeated calls are safe and
 * leave the buzzer OFF without reinitialising the peripherals.
 */
e53_sf1_status_t e53_sf1_beep_init(void);

/*
 * Turn the buzzer ON/OFF. Repeatedly setting the current state is a no-op.
 * Requires a successful e53_sf1_beep_init() first. OFF stops PWM3 rather than
 * only changing the software state.
 */
e53_sf1_status_t e53_sf1_beep_set(e53_sf1_beep_state_t state);

/*
 * Query the driver-maintained buzzer state. Returns E53_SF1_ERR_NOT_INIT until
 * e53_sf1_beep_init() succeeds. The returned state is only updated after the
 * underlying PWM operation succeeds.
 */
e53_sf1_status_t e53_sf1_beep_get_state(e53_sf1_beep_state_t *state);

/* Stable ASCII status label for serial logs. */
const char *e53_sf1_status_name(e53_sf1_status_t status);

#endif /* E53_SF1_H */
