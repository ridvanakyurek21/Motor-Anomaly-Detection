#ifndef NTC_TEST_HAL_H
#define NTC_TEST_HAL_H
#include <stdint.h>

typedef enum
{
    HAL_OK,
    HAL_ERROR,
    HAL_BUSY,
    HAL_TIMEOUT
} HAL_StatusTypeDef;

#define DISABLE 0U
#define ADC_RESOLUTION_12B 0U
#define ADC_DATAALIGN_RIGHT 0U
#define ADC_EXTERNALTRIGCONVEDGE_NONE 0U
#define ADC_SOFTWARE_START 15U

typedef struct
{
    uint32_t Resolution, DataAlign, ScanConvMode, ContinuousConvMode;
    uint32_t DiscontinuousConvMode, DMAContinuousRequests, NbrOfConversion;
    uint32_t ExternalTrigConvEdge, ExternalTrigConv;
} ADC_InitTypeDef;

typedef struct
{
    ADC_InitTypeDef Init;
} ADC_HandleTypeDef;

HAL_StatusTypeDef HAL_ADC_Start(ADC_HandleTypeDef *);
HAL_StatusTypeDef HAL_ADC_PollForConversion(ADC_HandleTypeDef *, uint32_t);
uint32_t HAL_ADC_GetValue(ADC_HandleTypeDef *);
HAL_StatusTypeDef HAL_ADC_Stop(ADC_HandleTypeDef *);
#endif
