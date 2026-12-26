/*
 * Pure software simulated weighing module for PurrWatch N4.
 *
 * Two independent simulated channels: FOOD and WATER. No GPIO, I2C, ADC or
 * PWM dependency; this is not an HX711 driver and its values are not real
 * measurements. Every valid sample carries source = PW_SOURCE_SIMULATED.
 */
#ifndef WEIGHT_SIM_H
#define WEIGHT_SIM_H

#include <stdint.h>

#include "sensor_frame.h"

#define WEIGHT_SIM_CHANNEL_COUNT 2U
#define WEIGHT_SIM_DEFAULT_COUNTS_PER_G 80.0f
#define WEIGHT_SIM_REFERENCE_COUNTS_PER_G 100.0f
#define WEIGHT_SIM_MAX_WEIGHT_G 100000.0f

typedef enum {
    WEIGHT_SIM_CHANNEL_FOOD = 0,
    WEIGHT_SIM_CHANNEL_WATER = 1
} weight_sim_channel_t;

typedef enum {
    WEIGHT_SIM_STATE_EMPTY = 0,
    WEIGHT_SIM_STATE_NORMAL,
    WEIGHT_SIM_STATE_TARED,
    WEIGHT_SIM_STATE_CALIBRATING,
    WEIGHT_SIM_STATE_ERROR
} weight_sim_state_t;

typedef enum {
    WEIGHT_SIM_OK = 0,
    WEIGHT_SIM_ERR_ARGUMENT = -1,
    WEIGHT_SIM_ERR_RANGE = -2,
    WEIGHT_SIM_ERR_INSUFFICIENT = -3,
    WEIGHT_SIM_ERR_CALIBRATION = -4,
    WEIGHT_SIM_ERR_STATE = -5
} weight_sim_status_t;

typedef struct {
    float weight_g;
    int32_t raw_counts;
    int32_t zero_offset_counts;
    float counts_per_g;
    uint8_t calibrated;
    uint8_t tared;
    uint8_t valid;
    weight_sim_state_t state;
    pw_data_source_t source;
} weight_sim_channel_state_t;

typedef struct {
    weight_sim_channel_state_t channels[WEIGHT_SIM_CHANNEL_COUNT];
    uint8_t initialized;
} weight_sim_t;

typedef struct {
    float weight_g;
    int32_t raw_counts;
    int32_t zero_offset_counts;
    float counts_per_g;
    uint8_t calibrated;
    uint8_t tared;
    uint8_t valid;
    weight_sim_state_t state;
    pw_data_source_t source;
    weight_sim_status_t status;
} weight_sim_sample_t;

/* Initialise or reset both channels to empty simulated state. */
weight_sim_status_t weight_sim_init(weight_sim_t *sim);
weight_sim_status_t weight_sim_reset(weight_sim_t *sim);
weight_sim_status_t weight_sim_reset_channel(weight_sim_t *sim, weight_sim_channel_t channel);

/* Set/add/consume net simulated weight; negative values and overflow are rejected. */
weight_sim_status_t weight_sim_set_weight(weight_sim_t *sim, weight_sim_channel_t channel, float grams);
weight_sim_status_t weight_sim_add(weight_sim_t *sim, weight_sim_channel_t channel, float grams);
weight_sim_status_t weight_sim_consume(weight_sim_t *sim, weight_sim_channel_t channel, float grams);

/* Tare current point; subsequent weight is measured relative to the tare point. */
weight_sim_status_t weight_sim_tare(weight_sim_t *sim, weight_sim_channel_t channel);

/*
 * Simulated calibration: place known_g on the simulated channel and update the
 * simulated counts-per-gram factor. On success the channel weight is known_g.
 * This only verifies software logic, not a real sensor calibration.
 */
weight_sim_status_t weight_sim_calibrate(weight_sim_t *sim, weight_sim_channel_t channel, float known_g);

/*
 * Read the channel state. Always resets *sample first and returns an error
 * without marking weight 0 g as valid when the channel is unusable.
 */
weight_sim_status_t weight_sim_read(const weight_sim_t *sim, weight_sim_channel_t channel,
                                    weight_sim_sample_t *sample);

void weight_sim_sample_reset(weight_sim_sample_t *sample);

const char *weight_sim_state_name(weight_sim_state_t state);
const char *weight_sim_status_name(weight_sim_status_t status);

#endif /* WEIGHT_SIM_H */
