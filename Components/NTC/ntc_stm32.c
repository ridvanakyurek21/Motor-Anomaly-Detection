#include "ntc_stm32.h"
#include <stddef.h>

static NTC_Status_t MapStatus(HAL_StatusTypeDef status)
{
    switch (status)
    {
    case HAL_OK:
        return NTC_OK;
    case HAL_BUSY:
        return NTC_ERROR_BUSY;
    case HAL_TIMEOUT:
        return NTC_ERROR_TIMEOUT;
    default:
        return NTC_ERROR_ADC;
    }
}

NTC_Status_t NTC_STM32_Init(NTC_STM32_Handle_t *handle, ADC_HandleTypeDef *adc,
                            const NTC_Config_t *config, uint16_t samples)
{
    NTC_Handle_t sensor = {0};
    NTC_Status_t result;
    if (handle == NULL || adc == NULL || config == NULL)
        return NTC_ERROR_NULL_POINTER;
    if (samples == 0U || samples > NTC_STM32_MAX_SAMPLES || config->adc_max_code != 4095U ||
        adc->Init.Resolution != ADC_RESOLUTION_12B || adc->Init.DataAlign != ADC_DATAALIGN_RIGHT ||
        adc->Init.ScanConvMode != DISABLE || adc->Init.ContinuousConvMode != DISABLE ||
        adc->Init.DiscontinuousConvMode != DISABLE || adc->Init.DMAContinuousRequests != DISABLE ||
        adc->Init.NbrOfConversion != 1U ||
        adc->Init.ExternalTrigConvEdge != ADC_EXTERNALTRIGCONVEDGE_NONE ||
        adc->Init.ExternalTrigConv != ADC_SOFTWARE_START)
        return NTC_ERROR_INVALID_PARAM;
    result = NTC_Init(&sensor, config);
    if (result != NTC_OK)
        return result;
    handle->sensor = sensor;
    handle->adc = adc;
    handle->samples = samples;
    handle->initialized = 1U;
    return NTC_OK;
}

NTC_Status_t NTC_STM32_ReadData(NTC_STM32_Handle_t *handle, NTC_STM32_Data_t *data)
{
    NTC_STM32_Data_t sample;
    uint32_t sum = 0U;
    if (handle == NULL || data == NULL)
        return NTC_ERROR_NULL_POINTER;
    if (handle->initialized == 0U || handle->adc == NULL)
        return NTC_ERROR_NOT_INITIALIZED;
    sample.adc_min = 4095U;
    sample.adc_max = 0U;
    sample.samples = handle->samples;
    for (uint16_t i = 0U; i < handle->samples; ++i)
    {
        uint32_t code;
        HAL_StatusTypeDef stopped;
        NTC_Status_t result = MapStatus(HAL_ADC_Start(handle->adc));
        if (result != NTC_OK)
            return result;
        result = MapStatus(HAL_ADC_PollForConversion(handle->adc, NTC_STM32_ADC_TIMEOUT_MS));
        code = result == NTC_OK ? HAL_ADC_GetValue(handle->adc) : 0U;
        stopped = HAL_ADC_Stop(handle->adc);
        if (result != NTC_OK)
            return result;
        if (stopped != HAL_OK)
            return MapStatus(stopped);
        if (code > 4095U)
            return NTC_ERROR_ADC;
        /* Validate each endpoint before averaging; OUT_OF_RANGE alone may be
         * noise near a configured temperature boundary, so convert the mean. */
        NTC_Data_t check;
        result = NTC_ConvertADC(&handle->sensor, code, &check);
        if (result != NTC_OK && result != NTC_ERROR_OUT_OF_RANGE)
            return result;
        if (code < sample.adc_min)
            sample.adc_min = code;
        if (code > sample.adc_max)
            sample.adc_max = code;
        sum += code;
    }
    NTC_Status_t result =
        NTC_ConvertADC(&handle->sensor, (sum + (uint32_t)handle->samples / 2U) / handle->samples,
                       &sample.measurement);
    if (result != NTC_OK)
        return result;
    *data = sample;
    return NTC_OK;
}
