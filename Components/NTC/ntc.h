/** @file ntc.h
 * @brief Portable C11 NTC voltage-divider conversion using the Beta model.
 * No HAL, heap, logging, peripheral setup or global mutable state.
 * Serialize handle configuration/conversion externally. All output is unchanged
 * on errors. Parameters describe the actual circuit, not a universal NTC.
 */
#ifndef NTC_H
#define NTC_H
#include <stdint.h>
#ifdef __cplusplus
extern "C"
{
#endif
#define NTC_DRIVER_VERSION_MAJOR 1U
#define NTC_DRIVER_VERSION_MINOR 0U
#define NTC_DRIVER_VERSION_PATCH 0U

    typedef enum
    {
        NTC_OK = 0,
        NTC_ERROR_NULL_POINTER = -1,
        NTC_ERROR_INVALID_PARAM = -2,
        NTC_ERROR_NOT_INITIALIZED = -3,
        NTC_ERROR_OPEN_CIRCUIT = -4,
        NTC_ERROR_SHORT_CIRCUIT = -5,
        NTC_ERROR_OUT_OF_RANGE = -6,
        NTC_ERROR_MATH = -7,
        NTC_ERROR_ADC = -8,
        NTC_ERROR_TIMEOUT = -9,
        NTC_ERROR_BUSY = -10
    } NTC_Status_t;

    typedef enum
    {
        NTC_LOW_SIDE = 0, /* supply -> fixed resistor -> ADC node -> NTC -> GND */
        NTC_HIGH_SIDE = 1 /* supply -> NTC -> ADC node -> fixed resistor -> GND */
    } NTC_Position_t;

    typedef struct
    {
        float nominal_resistance_ohm; /* R0 at reference_temperature_c */
        float reference_temperature_c;
        float beta_k;                /* Sensor-specific; must be confirmed. */
        float series_resistance_ohm; /* Prefer measured fixed resistor value. */
        float adc_reference_v;       /* Actual ADC VREF+/VDDA, not an arbitrary rail. */
        float excitation_v;          /* Actual divider supply; must be <= ADC ref. */
        float min_temperature_c;
        float max_temperature_c;
        uint32_t adc_max_code;      /* Right-aligned ADC: 12-bit = 4095. */
        uint32_t rail_margin_codes; /* Near-rail diagnostic zone, default 2 codes. */
        NTC_Position_t position;
    } NTC_Config_t;

    typedef struct
    {
        uint32_t adc_code;
        float voltage_v;
        float resistance_ohm;
        float temperature_c;
    } NTC_Data_t;

    typedef struct
    {
        NTC_Config_t config; /* Driver-managed after initialization. */
        uint8_t initialized;
    } NTC_Handle_t;

    /** Defaults: 10k at 25C, Beta 3950 K (PROVISIONAL), fixed 10k, 12-bit,
     * low-side NTC, 3.0V excitation/reference, valid range -30..105C.
     * Equal excitation and reference assumes the SAME physical supply. Their
     * absolute value cancels in resistance; voltage reporting still needs accuracy.
     * This probe's listing conflicts (3380 vs 3950). Confirm Beta/calibrate before
     * treating the temperature as accurate. No claim of sensor calibration. */
    NTC_Status_t NTC_GetDefaultConfig(NTC_Config_t *config);

    /** Validate and copy config. Invalid arguments leave existing handle unchanged.
     * No I/O. Safe with config == &handle->config. */
    NTC_Status_t NTC_Init(NTC_Handle_t *handle, const NTC_Config_t *config);

    /** Convert one ADC code. Uses 1/T = 1/T0 + ln(R/R0)/Beta, kelvin internally.
     * Near-rail OPEN/SHORT are diagnostic interpretations, not proof: a wiring
     * fault or extreme temperature can produce the same voltage. Only valid within
     * the stated sensor/circuit temperature range. No filtering/self-heating
     * correction. Output unchanged for invalid, near-rail or out-of-range input. */
    NTC_Status_t NTC_ConvertADC(const NTC_Handle_t *handle, uint32_t adc_code, NTC_Data_t *data);
#ifdef __cplusplus
}
#endif
#endif
