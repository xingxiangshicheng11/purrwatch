#include <stddef.h>
#include <string.h>

#include "weight_sim.h"

static uint8_t IsFiniteWeight(float grams)
{
    return (grams == grams && grams <= WEIGHT_SIM_MAX_WEIGHT_G &&
            grams >= -WEIGHT_SIM_MAX_WEIGHT_G) ? 1U : 0U;
}

static int32_t ToRawCounts(float grams, float counts_per_g)
{
    float counts = grams * counts_per_g;

    return (int32_t)(counts >= 0.0f ? (counts + 0.5f) : (counts - 0.5f));
}

static weight_sim_state_t StateForWeight(const weight_sim_channel_state_t *channel)
{
    if (!channel->valid) {
        return WEIGHT_SIM_STATE_ERROR;
    }
    if (channel->weight_g > 0.0f) {
        return WEIGHT_SIM_STATE_NORMAL;
    }
    return (channel->tared != 0U) ? WEIGHT_SIM_STATE_TARED : WEIGHT_SIM_STATE_EMPTY;
}

static void ResetChannelState(weight_sim_channel_state_t *channel)
{
    channel->weight_g = 0.0f;
    channel->raw_counts = 0;
    channel->zero_offset_counts = 0;
    channel->counts_per_g = WEIGHT_SIM_DEFAULT_COUNTS_PER_G;
    channel->calibrated = 0U;
    channel->tared = 0U;
    channel->valid = 1U;
    channel->state = WEIGHT_SIM_STATE_EMPTY;
    channel->source = PW_SOURCE_SIMULATED;
}

static uint8_t IsValidChannelArg(const weight_sim_t *sim, weight_sim_channel_t channel)
{
    return (sim != NULL && sim->initialized != 0U &&
            (channel == WEIGHT_SIM_CHANNEL_FOOD ||
             channel == WEIGHT_SIM_CHANNEL_WATER)) ? 1U : 0U;
}

static weight_sim_status_t EnsureUsableChannel(weight_sim_t *sim, weight_sim_channel_t channel,
                                               weight_sim_channel_state_t **out)
{
    weight_sim_channel_state_t *ch;

    if (!IsValidChannelArg(sim, channel)) {
        return WEIGHT_SIM_ERR_ARGUMENT;
    }
    ch = &sim->channels[channel];
    if (ch->valid == 0U || ch->state == WEIGHT_SIM_STATE_ERROR) {
        return WEIGHT_SIM_ERR_STATE;
    }
    if (ch->counts_per_g <= 0.0f) {
        ch->valid = 0U;
        ch->state = WEIGHT_SIM_STATE_ERROR;
        return WEIGHT_SIM_ERR_STATE;
    }
    *out = ch;
    return WEIGHT_SIM_OK;
}

static weight_sim_status_t SetNetWeight(weight_sim_channel_state_t *ch, float grams)
{
    if (!IsFiniteWeight(grams) || grams < 0.0f) {
        return WEIGHT_SIM_ERR_RANGE;
    }
    ch->weight_g = grams;
    ch->raw_counts = ch->zero_offset_counts + ToRawCounts(grams, ch->counts_per_g);
    ch->state = StateForWeight(ch);
    return WEIGHT_SIM_OK;
}

weight_sim_status_t weight_sim_init(weight_sim_t *sim)
{
    return weight_sim_reset(sim);
}

weight_sim_status_t weight_sim_reset(weight_sim_t *sim)
{
    uint32_t i;

    if (sim == NULL) {
        return WEIGHT_SIM_ERR_ARGUMENT;
    }
    memset(sim, 0, sizeof(*sim));
    for (i = 0U; i < WEIGHT_SIM_CHANNEL_COUNT; i++) {
        ResetChannelState(&sim->channels[i]);
    }
    sim->initialized = 1U;
    return WEIGHT_SIM_OK;
}

weight_sim_status_t weight_sim_reset_channel(weight_sim_t *sim, weight_sim_channel_t channel)
{
    if (!IsValidChannelArg(sim, channel)) {
        return WEIGHT_SIM_ERR_ARGUMENT;
    }
    ResetChannelState(&sim->channels[channel]);
    return WEIGHT_SIM_OK;
}

weight_sim_status_t weight_sim_set_weight(weight_sim_t *sim, weight_sim_channel_t channel, float grams)
{
    weight_sim_channel_state_t *ch = NULL;
    weight_sim_status_t status = EnsureUsableChannel(sim, channel, &ch);

    if (status != WEIGHT_SIM_OK) {
        return status;
    }
    return SetNetWeight(ch, grams);
}

weight_sim_status_t weight_sim_add(weight_sim_t *sim, weight_sim_channel_t channel, float grams)
{
    weight_sim_channel_state_t *ch = NULL;
    weight_sim_status_t status = EnsureUsableChannel(sim, channel, &ch);

    if (status != WEIGHT_SIM_OK) {
        return status;
    }
    if (grams < 0.0f || !IsFiniteWeight(grams)) {
        return WEIGHT_SIM_ERR_RANGE;
    }
    if (ch->weight_g + grams > WEIGHT_SIM_MAX_WEIGHT_G) {
        return WEIGHT_SIM_ERR_RANGE;
    }
    return SetNetWeight(ch, ch->weight_g + grams);
}

weight_sim_status_t weight_sim_consume(weight_sim_t *sim, weight_sim_channel_t channel, float grams)
{
    weight_sim_channel_state_t *ch = NULL;
    weight_sim_status_t status = EnsureUsableChannel(sim, channel, &ch);

    if (status != WEIGHT_SIM_OK) {
        return status;
    }
    if (grams < 0.0f || !IsFiniteWeight(grams)) {
        return WEIGHT_SIM_ERR_RANGE;
    }
    if (grams > ch->weight_g) {
        return WEIGHT_SIM_ERR_INSUFFICIENT;
    }
    return SetNetWeight(ch, ch->weight_g - grams);
}

weight_sim_status_t weight_sim_tare(weight_sim_t *sim, weight_sim_channel_t channel)
{
    weight_sim_channel_state_t *ch = NULL;
    weight_sim_status_t status = EnsureUsableChannel(sim, channel, &ch);

    if (status != WEIGHT_SIM_OK) {
        return status;
    }
    ch->zero_offset_counts = ch->raw_counts;
    ch->weight_g = 0.0f;
    ch->raw_counts = ch->zero_offset_counts;
    ch->tared = 1U;
    ch->state = WEIGHT_SIM_STATE_TARED;
    return WEIGHT_SIM_OK;
}

weight_sim_status_t weight_sim_calibrate(weight_sim_t *sim, weight_sim_channel_t channel, float known_g)
{
    weight_sim_channel_state_t *ch = NULL;
    weight_sim_status_t status = EnsureUsableChannel(sim, channel, &ch);
    float new_counts_per_g;
    int32_t raw_delta;

    if (status != WEIGHT_SIM_OK) {
        return status;
    }
    if (!IsFiniteWeight(known_g) || known_g <= 0.0f) {
        ch->valid = 0U;
        ch->state = WEIGHT_SIM_STATE_ERROR;
        return WEIGHT_SIM_ERR_CALIBRATION;
    }

    ch->state = WEIGHT_SIM_STATE_CALIBRATING;
    raw_delta = ToRawCounts(known_g, WEIGHT_SIM_REFERENCE_COUNTS_PER_G);
    if (raw_delta <= 0) {
        ch->valid = 0U;
        ch->state = WEIGHT_SIM_STATE_ERROR;
        return WEIGHT_SIM_ERR_CALIBRATION;
    }
    new_counts_per_g = (float)raw_delta / known_g;
    if (!(new_counts_per_g > 0.0f) || new_counts_per_g > WEIGHT_SIM_MAX_WEIGHT_G) {
        ch->valid = 0U;
        ch->state = WEIGHT_SIM_STATE_ERROR;
        return WEIGHT_SIM_ERR_CALIBRATION;
    }
    ch->counts_per_g = new_counts_per_g;
    ch->calibrated = 1U;
    ch->weight_g = known_g;
    ch->raw_counts = ch->zero_offset_counts + raw_delta;
    ch->state = StateForWeight(ch);
    return WEIGHT_SIM_OK;
}

void weight_sim_sample_reset(weight_sim_sample_t *sample)
{
    if (sample == NULL) {
        return;
    }
    memset(sample, 0, sizeof(*sample));
    sample->valid = 0U;
    sample->state = WEIGHT_SIM_STATE_ERROR;
    sample->source = PW_SOURCE_SIMULATED;
    sample->status = WEIGHT_SIM_ERR_ARGUMENT;
}

weight_sim_status_t weight_sim_read(const weight_sim_t *sim, weight_sim_channel_t channel,
                                    weight_sim_sample_t *sample)
{
    const weight_sim_channel_state_t *ch;
    weight_sim_status_t status = WEIGHT_SIM_OK;

    if (sample == NULL) {
        return WEIGHT_SIM_ERR_ARGUMENT;
    }
    weight_sim_sample_reset(sample);
    if (!IsValidChannelArg(sim, channel)) {
        sample->status = WEIGHT_SIM_ERR_ARGUMENT;
        return WEIGHT_SIM_ERR_ARGUMENT;
    }
    ch = &sim->channels[channel];
    sample->counts_per_g = ch->counts_per_g;
    sample->calibrated = ch->calibrated;
    sample->tared = ch->tared;
    sample->state = ch->state;
    sample->source = PW_SOURCE_SIMULATED;
    if (ch->valid == 0U || ch->state == WEIGHT_SIM_STATE_ERROR) {
        sample->valid = 0U;
        sample->state = WEIGHT_SIM_STATE_ERROR;
        sample->status = WEIGHT_SIM_ERR_STATE;
        return WEIGHT_SIM_ERR_STATE;
    }
    sample->weight_g = ch->weight_g;
    sample->raw_counts = ch->raw_counts;
    sample->zero_offset_counts = ch->zero_offset_counts;
    sample->valid = 1U;
    sample->status = status;
    return status;
}

const char *weight_sim_state_name(weight_sim_state_t state)
{
    switch (state) {
        case WEIGHT_SIM_STATE_EMPTY:
            return "EMPTY";
        case WEIGHT_SIM_STATE_NORMAL:
            return "NORMAL";
        case WEIGHT_SIM_STATE_TARED:
            return "TARED";
        case WEIGHT_SIM_STATE_CALIBRATING:
            return "CALIBRATING";
        case WEIGHT_SIM_STATE_ERROR:
            return "ERROR";
        default:
            return "UNKNOWN";
    }
}

const char *weight_sim_status_name(weight_sim_status_t status)
{
    switch (status) {
        case WEIGHT_SIM_OK:
            return "OK";
        case WEIGHT_SIM_ERR_ARGUMENT:
            return "ERR_ARGUMENT";
        case WEIGHT_SIM_ERR_RANGE:
            return "ERR_RANGE";
        case WEIGHT_SIM_ERR_INSUFFICIENT:
            return "ERR_INSUFFICIENT";
        case WEIGHT_SIM_ERR_CALIBRATION:
            return "ERR_CALIBRATION";
        case WEIGHT_SIM_ERR_STATE:
            return "ERR_STATE";
        default:
            return "ERR_UNKNOWN";
    }
}
