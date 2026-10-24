/** @file ntc_stm32.h @brief STM32F4 single-channel ADC acquisition adapter. */
#ifndef NTC_STM32_H
#define NTC_STM32_H
#include "ntc.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif
#define NTC_STM32_MAX_SAMPLES 64U
#define NTC_STM32_ADC_TIMEOUT_MS 5U

    typedef struct
    {
        NTC_Handle_t sensor;
        ADC_HandleTypeDef *adc;
        uint16_t samples;
        uint8_t initialized;
    } NTC_STM32_Handle_t;

    typedef struct
    {
        NTC_Data_t measurement;
        uint32_t adc_min;
        uint32_t adc_max;
        uint16_t samples;
    } NTC_STM32_Data_t;

    /** ADC must already be initialized: 12-bit, right-aligned, one channel,
     * software trigger, scan/continuous/discontinuous/DMA-continuous disabled.
     * Adapter owns conversions on that ADC. Do not concurrently use DMA/IT/other
     * channels. No GPIO/clock/channel configuration is performed here.
     * samples = 1..64. Config adc_max_code must be 4095.
     * On argument error existing adapter state is unchanged; no ADC access. */
    NTC_Status_t NTC_STM32_Init(NTC_STM32_Handle_t *handle, ADC_HandleTypeDef *adc,
                                const NTC_Config_t *config, uint16_t samples);

    /** Average samples in ADC-code space, round once, convert once. Reports min/max
     * to expose noise. Samples are a short burst, not an evenly timed long filter.
     * A near-rail extreme sample aborts the whole batch (does not average a fault
     * into a valid temperature). Start/Poll/Get/Stop each single conversion.
     * Stop is attempted after every successful Start, including Poll failures.
     * First operation error wins over a subsequent cleanup error. Failed reads do
     * not modify output; next call retries. Stop/start hardware errors may require
     * application-level HAL_ADC_DeInit/Init recovery. No lock or auto-reset here.
     * Blocking main/task API, never ISR; running HAL tick required. Poll timeout is
     * 5ms PER sample, not a single whole-call deadline. */
    NTC_Status_t NTC_STM32_ReadData(NTC_STM32_Handle_t *handle, NTC_STM32_Data_t *data);
#ifdef __cplusplus
}
#endif
#endif
