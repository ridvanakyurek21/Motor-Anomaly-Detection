#include "ntc_stm32.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
static ADC_HandleTypeDef adc;
static unsigned calls, fail_at, gets, stops, comparisons;
static uint32_t codes[64];
static HAL_StatusTypeDef failure;

static void fixture(void)
{
    memset(&adc, 0, sizeof(adc));
    adc.Init.NbrOfConversion = 1;
    adc.Init.ExternalTrigConv = ADC_SOFTWARE_START;
    calls = fail_at = gets = stops = 0;
    failure = HAL_ERROR;
    for (unsigned i = 0; i < 64; ++i)
        codes[i] = 2048;
}

static HAL_StatusTypeDef operation(ADC_HandleTypeDef *a)
{
    assert(a == &adc);
    ++calls;
    return calls == fail_at ? failure : HAL_OK;
}

HAL_StatusTypeDef HAL_ADC_Start(ADC_HandleTypeDef *a)
{
    return operation(a);
}

HAL_StatusTypeDef HAL_ADC_PollForConversion(ADC_HandleTypeDef *a, uint32_t timeout)
{
    assert(timeout == 5);
    return operation(a);
}

uint32_t HAL_ADC_GetValue(ADC_HandleTypeDef *a)
{
    assert(a == &adc && gets < 64);
    return codes[gets++];
}

HAL_StatusTypeDef HAL_ADC_Stop(ADC_HandleTypeDef *a)
{
    ++stops;
    return operation(a);
}

static NTC_Handle_t model(void)
{
    NTC_Config_t c;
    NTC_Handle_t h;
    assert(NTC_GetDefaultConfig(&c) == NTC_OK);
    assert(NTC_Init(&h, &c) == NTC_OK);
    return h;
}

static void reference_tests(void)
{
    NTC_Handle_t h = model();
    for (unsigned topology = 0; topology < 2; ++topology)
        for (unsigned beta = 0; beta < 2; ++beta)
            for (unsigned rails = 0; rails < 2; ++rails)
            {
                NTC_Config_t c = h.config;
                c.position = (NTC_Position_t)topology;
                c.beta_k = beta ? 3380.0f : 3950.0f;
                c.adc_reference_v = rails ? 3.3f : 3.0f;
                c.excitation_v = 3.0f;
                assert(NTC_Init(&h, &c) == NTC_OK);
                for (uint32_t code = 0; code <= 4095; ++code)
                {
                    NTC_Data_t d;
                    memset(&d, 0x5A, sizeof(d));
                    NTC_Data_t saved = d;
                    NTC_Status_t s = NTC_ConvertADC(&h, code, &d);
                    double fraction =
                        (double)code / 4095.0 * (double)c.adc_reference_v / (double)c.excitation_v;
                    double margin = 2.0 / 4095.0;
                    if (fraction <= margin)
                    {
                        assert(s == (topology ? NTC_ERROR_OPEN_CIRCUIT : NTC_ERROR_SHORT_CIRCUIT));
                    }
                    else if (fraction >= 1.0 - margin)
                    {
                        assert(s == (topology ? NTC_ERROR_SHORT_CIRCUIT : NTC_ERROR_OPEN_CIRCUIT));
                    }
                    else
                    {
                        double r = 10000.0 * (topology ? (1.0 - fraction) / fraction
                                                       : fraction / (1.0 - fraction));
                        double t =
                            1.0 / (1.0 / 298.15 + log(r / 10000.0) / (double)c.beta_k) - 273.15;
                        if (t < -30.0 || t > 105.0)
                            assert(s == NTC_ERROR_OUT_OF_RANGE);
                        else
                        {
                            assert(s == NTC_OK && isfinite(d.temperature_c));
                            assert(fabs((double)d.temperature_c - t) < 0.002);
                            assert(fabs((double)d.resistance_ohm - r) < r * 0.0001);
                            ++comparisons;
                        }
                    }
                    if (s != NTC_OK)
                        assert(memcmp(&d, &saved, sizeof(d)) == 0);
                }
            }
    /* Forward physics -> quantized ADC -> inverse conversion at known temperatures. */
    h = model();
    for (int temp = -25; temp <= 100; ++temp)
    {
        double r = 10000.0 * exp(3950.0 * (1.0 / ((double)temp + 273.15) - 1.0 / 298.15));
        uint32_t code = (uint32_t)lround(4095.0 * r / (10000.0 + r));
        NTC_Data_t d;
        assert(NTC_ConvertADC(&h, code, &d) == NTC_OK);
        assert(fabs((double)d.temperature_c - (double)temp) < 0.2);
    }
    NTC_Data_t a, b;
    assert(NTC_ConvertADC(&h, 2048, &a) == NTC_OK && fabsf(a.temperature_c - 25) < 0.02f);
    assert(NTC_ConvertADC(&h, 1500, &b) == NTC_OK && b.temperature_c > a.temperature_c);
    NTC_Config_t c = h.config;
    c.adc_reference_v = c.excitation_v = 3.3f;
    assert(NTC_Init(&h, &c) == NTC_OK && NTC_ConvertADC(&h, 2048, &b) == NTC_OK);
    assert(fabsf(a.temperature_c - b.temperature_c) < 0.0001f);
    puts("  32,768 ADC-code cases: both topologies, both Beta values, equal/unequal rails");
}

static void parameter_tests(void)
{
    NTC_Handle_t h = model(), saved = h;
    NTC_Data_t d;
    assert(NTC_GetDefaultConfig(NULL) == NTC_ERROR_NULL_POINTER);
    assert(NTC_Init(NULL, &h.config) == NTC_ERROR_NULL_POINTER);
    assert(NTC_Init(&h, NULL) == NTC_ERROR_NULL_POINTER);
    assert(NTC_ConvertADC(NULL, 1000, &d) == NTC_ERROR_NULL_POINTER);
    assert(NTC_ConvertADC(&h, 1000, NULL) == NTC_ERROR_NULL_POINTER);
    assert(NTC_ConvertADC(&h, 4096, &d) == NTC_ERROR_INVALID_PARAM);
    for (unsigned i = 0; i < 16; ++i)
    {
        NTC_Config_t c = h.config;
        switch (i)
        {
        case 0:
            c.beta_k = 0;
            break;
        case 1:
            c.beta_k = NAN;
            break;
        case 2:
            c.nominal_resistance_ohm = -1;
            break;
        case 3:
            c.series_resistance_ohm = INFINITY;
            break;
        case 4:
            c.adc_reference_v = 0;
            break;
        case 5:
            c.excitation_v = 3.5f;
            break;
        case 6:
            c.min_temperature_c = 106;
            break;
        case 7:
            c.max_temperature_c = NAN;
            break;
        case 8:
            c.adc_max_code = 0;
            break;
        case 9:
            c.adc_max_code = 65536;
            break;
        case 10:
            c.rail_margin_codes = 0;
            break;
        case 11:
            c.rail_margin_codes = 4095;
            break;
        case 12:
            c.position = (NTC_Position_t)-1;
            break;
        case 13:
            c.reference_temperature_c = -273.15f;
            break;
        case 14:
            c.min_temperature_c = 105;
            break;
        default:
            c.excitation_v = NAN;
            break;
        }
        assert(NTC_Init(&h, &c) == NTC_ERROR_INVALID_PARAM);
        assert(memcmp(&h, &saved, sizeof(h)) == 0);
    }
    assert(NTC_Init(&h, &h.config) == NTC_OK);
    memset(&h, 0, sizeof(h));
    assert(NTC_ConvertADC(&h, 2048, &d) == NTC_ERROR_NOT_INITIALIZED);
}

static void adapter_tests(void)
{
    fixture();
    NTC_Handle_t h = model();
    NTC_STM32_Handle_t a;
    assert(NTC_STM32_Init(&a, &adc, &h.config, 32) == NTC_OK);
    for (unsigned i = 0; i < 32; ++i)
        codes[i] = (i % 2U) ? 2047U : 2049U;
    NTC_STM32_Data_t d;
    assert(NTC_STM32_ReadData(&a, &d) == NTC_OK);
    assert(d.measurement.adc_code == 2048 && d.adc_min == 2047 && d.adc_max == 2049);
    assert(d.samples == 32 && gets == 32 && stops == 32 && calls == 96);
    /* Inject every Start/Poll/Stop failure, including a partial batch. */
    for (unsigned at = 1; at <= 96; ++at)
    {
        fixture();
        fail_at = at;
        failure = (at % 2U) ? HAL_TIMEOUT : HAL_BUSY;
        memset(&d, 0x5A, sizeof(d));
        NTC_STM32_Data_t saved = d;
        NTC_Status_t s = NTC_STM32_ReadData(&a, &d);
        assert(s == ((at % 2U) ? NTC_ERROR_TIMEOUT : NTC_ERROR_BUSY));
        assert(memcmp(&d, &saved, sizeof(d)) == 0);
        if (at % 3U == 2U)
            assert(stops == (at / 3U) + 1U); /* Poll failure still stops. */
        fixture();
        assert(NTC_STM32_ReadData(&a, &d) == NTC_OK);
    }
    fixture();
    codes[15] = 0;
    assert(NTC_STM32_ReadData(&a, &d) == NTC_ERROR_SHORT_CIRCUIT && stops == 16);
    fixture();
    codes[15] = 4095;
    assert(NTC_STM32_ReadData(&a, &d) == NTC_ERROR_OPEN_CIRCUIT && stops == 16);
    fixture();
    codes[0] = 4096;
    assert(NTC_STM32_ReadData(&a, &d) == NTC_ERROR_ADC && stops == 1);
    fixture();
    fail_at = 1;
    failure = HAL_ERROR;
    assert(NTC_STM32_ReadData(&a, &d) == NTC_ERROR_ADC);
    fixture();
    assert(NTC_STM32_Init(&a, &adc, &h.config, 64) == NTC_OK);
    assert(NTC_STM32_ReadData(&a, &d) == NTC_OK && gets == 64);
    fixture();
    assert(NTC_STM32_Init(&a, &adc, &h.config, 1) == NTC_OK);
    assert(NTC_STM32_ReadData(&a, &d) == NTC_OK && gets == 1);
    assert(NTC_STM32_Init(&a, &adc, &h.config, 0) == NTC_ERROR_INVALID_PARAM);
    assert(NTC_STM32_Init(&a, &adc, &h.config, 65) == NTC_ERROR_INVALID_PARAM);
    assert(NTC_STM32_Init(NULL, &adc, &h.config, 1) == NTC_ERROR_NULL_POINTER);
    assert(NTC_STM32_Init(&a, NULL, &h.config, 1) == NTC_ERROR_NULL_POINTER);
    assert(NTC_STM32_ReadData(&a, NULL) == NTC_ERROR_NULL_POINTER);
    assert(NTC_STM32_ReadData(NULL, &d) == NTC_ERROR_NULL_POINTER);
    for (unsigned i = 0; i < 9; ++i)
    {
        fixture();
        switch (i)
        {
        case 0:
            adc.Init.Resolution = 1;
            break;
        case 1:
            adc.Init.DataAlign = 1;
            break;
        case 2:
            adc.Init.ScanConvMode = 1;
            break;
        case 3:
            adc.Init.ContinuousConvMode = 1;
            break;
        case 4:
            adc.Init.DiscontinuousConvMode = 1;
            break;
        case 5:
            adc.Init.DMAContinuousRequests = 1;
            break;
        case 6:
            adc.Init.NbrOfConversion = 2;
            break;
        case 7:
            adc.Init.ExternalTrigConvEdge = 1;
            break;
        default:
            adc.Init.ExternalTrigConv = 0;
            break;
        }
        NTC_STM32_Handle_t saved = a;
        assert(NTC_STM32_Init(&a, &adc, &h.config, 1) == NTC_ERROR_INVALID_PARAM);
        assert(memcmp(&a, &saved, sizeof(a)) == 0 && calls == 0);
    }
    memset(&a, 0, sizeof(a));
    assert(NTC_STM32_ReadData(&a, &d) == NTC_ERROR_NOT_INITIALIZED);
    puts("  96 ADC transaction fault injections; averaging, rail faults and cleanup verified");
}

int main(void)
{
    reference_tests();
    parameter_tests();
    adapter_tests();
    printf("All NTC tests passed (%u in-range double-reference comparisons).\n", comparisons);
    return 0;
}
