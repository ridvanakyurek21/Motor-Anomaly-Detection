#include "ntc.h"
#include <math.h>
#include <stddef.h>
#include <string.h>

static int InRange(float value, float low, float high)
{
    return isfinite(value) && value >= low && value <= high;
}

static NTC_Status_t Validate(const NTC_Config_t *c)
{
    if (!InRange(c->nominal_resistance_ohm, 10.0f, 1.0e7f) ||
        !InRange(c->series_resistance_ohm, 10.0f, 1.0e7f) ||
        !InRange(c->beta_k, 100.0f, 100000.0f) ||
        !InRange(c->reference_temperature_c, -100.0f, 200.0f) ||
        !InRange(c->adc_reference_v, 0.1f, 5.0f) ||
        !InRange(c->excitation_v, 0.1f, c->adc_reference_v) ||
        !InRange(c->min_temperature_c, -100.0f, 300.0f) ||
        !InRange(c->max_temperature_c, -100.0f, 300.0f) ||
        c->min_temperature_c >= c->max_temperature_c || c->adc_max_code < 255U ||
        c->adc_max_code > 65535U || c->rail_margin_codes == 0U ||
        c->rail_margin_codes > c->adc_max_code / 8U ||
        (c->position != NTC_LOW_SIDE && c->position != NTC_HIGH_SIDE))
        return NTC_ERROR_INVALID_PARAM;
    return NTC_OK;
}

NTC_Status_t NTC_GetDefaultConfig(NTC_Config_t *config)
{
    if (config == NULL)
        return NTC_ERROR_NULL_POINTER;
    (void)memset(config, 0, sizeof(*config));
    config->nominal_resistance_ohm = 10000.0f;
    config->reference_temperature_c = 25.0f;
    config->beta_k = 3950.0f;
    config->series_resistance_ohm = 10000.0f;
    config->adc_reference_v = 3.0f;
    config->excitation_v = 3.0f;
    config->min_temperature_c = -30.0f;
    config->max_temperature_c = 105.0f;
    config->adc_max_code = 4095U;
    config->rail_margin_codes = 2U;
    config->position = NTC_LOW_SIDE;
    return NTC_OK;
}

NTC_Status_t NTC_Init(NTC_Handle_t *handle, const NTC_Config_t *config)
{
    NTC_Status_t result;
    if (handle == NULL || config == NULL)
        return NTC_ERROR_NULL_POINTER;
    result = Validate(config);
    if (result != NTC_OK)
        return result;
    handle->config = *config;
    handle->initialized = 1U;
    return NTC_OK;
}

NTC_Status_t NTC_ConvertADC(const NTC_Handle_t *handle, uint32_t adc_code, NTC_Data_t *data)
{
    NTC_Data_t sample;
    const NTC_Config_t *c;
    float fraction, excitation_code, inverse_k;
    if (handle == NULL || data == NULL)
        return NTC_ERROR_NULL_POINTER;
    if (handle->initialized == 0U)
        return NTC_ERROR_NOT_INITIALIZED;
    c = &handle->config;
    if (adc_code > c->adc_max_code)
        return NTC_ERROR_INVALID_PARAM;
    sample.adc_code = adc_code;
    sample.voltage_v = ((float)adc_code / (float)c->adc_max_code) * c->adc_reference_v;
    /* Compare in code space so exact rail boundaries do not drift through
     * repeated voltage rounding, especially for ratiometric equal rails. */
    excitation_code = (float)adc_code * (c->adc_reference_v / c->excitation_v);
    fraction = excitation_code / (float)c->adc_max_code;
    if (excitation_code <= (float)c->rail_margin_codes)
        return c->position == NTC_LOW_SIDE ? NTC_ERROR_SHORT_CIRCUIT : NTC_ERROR_OPEN_CIRCUIT;
    if (excitation_code >= (float)(c->adc_max_code - c->rail_margin_codes))
        return c->position == NTC_LOW_SIDE ? NTC_ERROR_OPEN_CIRCUIT : NTC_ERROR_SHORT_CIRCUIT;
    sample.resistance_ohm =
        c->series_resistance_ohm *
        (c->position == NTC_LOW_SIDE ? fraction / (1.0f - fraction) : (1.0f - fraction) / fraction);
    inverse_k = 1.0f / (c->reference_temperature_c + 273.15f) +
                logf(sample.resistance_ohm / c->nominal_resistance_ohm) / c->beta_k;
    if (!isfinite(inverse_k) || inverse_k <= 0.0f)
        return NTC_ERROR_MATH;
    sample.temperature_c = 1.0f / inverse_k - 273.15f;
    if (!isfinite(sample.temperature_c))
        return NTC_ERROR_MATH;
    if (sample.temperature_c < c->min_temperature_c || sample.temperature_c > c->max_temperature_c)
        return NTC_ERROR_OUT_OF_RANGE;
    *data = sample;
    return NTC_OK;
}
