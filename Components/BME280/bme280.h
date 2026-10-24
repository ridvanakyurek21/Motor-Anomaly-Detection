/**
 ******************************************************************************
 * @file    bme280.h
 * @brief   Public driver interface for the Bosch BME280 environmental sensor.
 *
 * @details Portable callback-based blocking I2C driver interface.
 *          Call from thread/main-loop context with a running millisecond tick and
 *          working delay callback. Do not call from an interrupt handler.
 *          Calls on the same handle must be serialized by the application;
 *          shared I2C buses also require application-level serialization.
 *          No dynamic allocation is used.
 *          Supports temperature, pressure and relative humidity measurement.
 *
 * @note    I2C address is an unshifted 7-bit address: 0x76 or 0x77.
 * @note    Expected BME280 chip ID: 0x60.
 * @note    Temperature output: degrees Celsius.
 * @note    Pressure output: Pascals (Pa).
 * @note    Humidity output: relative humidity (%RH).
 *
 * @version 1.2.0
 ******************************************************************************
 */

#ifndef BME280_H
#define BME280_H

#ifdef __cplusplus
extern "C"
{
#endif

    /* Includes -----------------------------------------------------------------*/

#include <stdint.h>

    /* Driver version -----------------------------------------------------------*/

#define BME280_DRIVER_VERSION_MAJOR 1U
#define BME280_DRIVER_VERSION_MINOR 2U
#define BME280_DRIVER_VERSION_PATCH 0U

    /* Device identification ----------------------------------------------------*/

#define BME280_CHIP_ID 0x60U

/* I2C addresses ------------------------------------------------------------*/

/**
 * @brief Primary I2C address (SDO connected to GND).
 */
#define BME280_I2C_ADDR_PRIMARY 0x76U

/**
 * @brief Secondary I2C address (SDO connected to VDDIO).
 */
#define BME280_I2C_ADDR_SECONDARY 0x77U

    /* Register addresses -------------------------------------------------------*/

#define BME280_REG_CALIB_TP_START 0x88U
#define BME280_REG_CALIB_H1 0xA1U
#define BME280_REG_CHIP_ID 0xD0U
#define BME280_REG_RESET 0xE0U
#define BME280_REG_CALIB_H_START 0xE1U
#define BME280_REG_CTRL_HUM 0xF2U
#define BME280_REG_STATUS 0xF3U
#define BME280_REG_CTRL_MEAS 0xF4U
#define BME280_REG_CONFIG 0xF5U
#define BME280_REG_PRESS_MSB 0xF7U
#define BME280_REG_SOFT_RESET_VALUE 0xB6U

    /* Status codes -------------------------------------------------------------*/

    /**
     * @brief Return codes for BME280 driver operations.
     */
    typedef enum
    {
        BME280_OK = 0,

        BME280_ERROR_NULL_POINTER = -1,
        BME280_ERROR_INVALID_PARAM = -2,
        BME280_ERROR_NOT_INITIALIZED = -3,
        BME280_ERROR_DEVICE_NOT_FOUND = -4,
        BME280_ERROR_I2C = -5,
        BME280_ERROR_TIMEOUT = -6,
        BME280_ERROR_CALIBRATION = -7,
        BME280_ERROR_NOT_READY = -8

    } BME280_Status_t;

    /* Operating modes -----------------------------------------------------------*/

    /**
     * @brief BME280 operating mode.
     */
    typedef enum
    {
        BME280_MODE_SLEEP = 0x00U,
        BME280_MODE_FORCED = 0x01U,
        BME280_MODE_NORMAL = 0x03U

    } BME280_Mode_t;

    /* Oversampling --------------------------------------------------------------*/

    /**
     * @brief Hardware oversampling encodings.
     * @note SKIPPED describes the hardware encoding only. Configure() rejects it:
     *       this driver always returns all three compensated measurements.
     */
    typedef enum
    {
        BME280_OVERSAMPLING_SKIPPED = 0x00U,
        BME280_OVERSAMPLING_X1 = 0x01U,
        BME280_OVERSAMPLING_X2 = 0x02U,
        BME280_OVERSAMPLING_X4 = 0x03U,
        BME280_OVERSAMPLING_X8 = 0x04U,
        BME280_OVERSAMPLING_X16 = 0x05U

    } BME280_Oversampling_t;

    /* IIR filter ----------------------------------------------------------------*/

    /**
     * @brief Internal IIR filter coefficient.
     */
    typedef enum
    {
        BME280_FILTER_OFF = 0x00U,
        BME280_FILTER_X2 = 0x01U,
        BME280_FILTER_X4 = 0x02U,
        BME280_FILTER_X8 = 0x03U,
        BME280_FILTER_X16 = 0x04U

    } BME280_Filter_t;

    /* Standby duration ----------------------------------------------------------*/

    /**
     * @brief Standby duration between measurements in normal mode.
     */
    typedef enum
    {
        BME280_STANDBY_0_5_MS = 0x00U,
        BME280_STANDBY_62_5_MS = 0x01U,
        BME280_STANDBY_125_MS = 0x02U,
        BME280_STANDBY_250_MS = 0x03U,
        BME280_STANDBY_500_MS = 0x04U,
        BME280_STANDBY_1000_MS = 0x05U,
        BME280_STANDBY_10_MS = 0x06U,
        BME280_STANDBY_20_MS = 0x07U

    } BME280_Standby_t;

    /* Configuration -------------------------------------------------------------*/

    /**
     * @brief BME280 measurement and operating configuration.
     */
    typedef struct
    {
        BME280_Oversampling_t temperature_oversampling;
        BME280_Oversampling_t pressure_oversampling;
        BME280_Oversampling_t humidity_oversampling;

        BME280_Filter_t filter;
        BME280_Standby_t standby_time;
        BME280_Mode_t mode;

    } BME280_Config_t;

    /* Measurement data -----------------------------------------------------------*/

    /**
     * @brief Compensated sensor measurements.
     *
     * temperature_c    : degrees Celsius
     * pressure_pa      : Pascals
     * humidity_percent : relative humidity in percent (%RH)
     */
    typedef struct
    {
        float temperature_c;
        float pressure_pa;
        float humidity_percent;

    } BME280_Data_t;

    /* Factory calibration coefficients -----------------------------------------*/

    /**
     * @brief Factory calibration data used for compensation.
     *
     * Driver-managed structure. Application code should not modify it.
     */
    typedef struct
    {
        /* Temperature calibration */
        uint16_t dig_T1;
        int16_t dig_T2;
        int16_t dig_T3;

        /* Pressure calibration */
        uint16_t dig_P1;
        int16_t dig_P2;
        int16_t dig_P3;
        int16_t dig_P4;
        int16_t dig_P5;
        int16_t dig_P6;
        int16_t dig_P7;
        int16_t dig_P8;
        int16_t dig_P9;

        /* Humidity calibration */
        uint8_t dig_H1;
        int16_t dig_H2;
        uint8_t dig_H3;
        int16_t dig_H4;
        int16_t dig_H5;
        int8_t dig_H6;

    } BME280_Calibration_t;

    /* Portable platform interface ----------------------------------------------*/

    /** All addresses are unshifted 7-bit. Callback timeout is a millisecond budget
     * for that transfer; read must obtain exactly length consecutive registers.
     * Status mapping must preserve TIMEOUT separately from I2C errors. Callback
     * context may be NULL if the platform does not need context. The tick must
     * advance during I/O/delays and wrap modulo 2^32. delay_ms must not return early.
     * Callbacks must not re-enter the same handle. Caller serializes shared buses.
     * The interface is copied; callback context must outlive the initialized device.
     * For unchanged STM32 behavior include bme280_stm32.h and use BME280_Init(). */
    typedef BME280_Status_t (*BME280_ReadFn)(void *context, uint8_t address, uint8_t reg,
                                             uint8_t *data, uint16_t length, uint32_t timeout_ms);
    typedef BME280_Status_t (*BME280_WriteFn)(void *context, uint8_t address, uint8_t reg,
                                              const uint8_t *data, uint16_t length,
                                              uint32_t timeout_ms);
    typedef uint32_t (*BME280_GetTickFn)(void *context);
    typedef void (*BME280_DelayFn)(void *context, uint32_t delay_ms);

    typedef struct
    {
        void *context;
        BME280_ReadFn read;
        BME280_WriteFn write;
        BME280_GetTickFn get_tick;
        BME280_DelayFn delay_ms;
    } BME280_Bus_t;

    /* Device handle --------------------------------------------------------------*/

    /**
     * @brief BME280 device instance and driver state.
     *
     * The application allocates one handle per physical sensor.
     * Initialize with BME280_InitWithBus() or the STM32 adapter before other calls.
     * All fields are driver-managed; applications may inspect but must not modify
     * them. The callback context must remain valid for the entire device lifetime.
     *
     * i2c_address is the unshifted 7-bit address (0x76 or 0x77).
     */
    typedef struct
    {
        /* Compatibility/diagnostic context, not dereferenced by the portable core.
         * STM32 adapter sets this to the HAL I2C handle. Do not modify. */
        void *i2c;

        uint8_t i2c_address;
        uint8_t chip_id;
        uint8_t initialized;

        BME280_Config_t config;
        BME280_Calibration_t calibration;

        int32_t t_fine;

        BME280_Bus_t bus;

    } BME280_Handle_t;

    /* Public API ----------------------------------------------------------------*/

    /**
     * @brief Load recommended default configuration.
     *
     * Defaults:
     *   Temperature oversampling = X1
     *   Pressure oversampling    = X1
     *   Humidity oversampling    = X1
     *   Filter                   = OFF
     *   Standby                  = 1000 ms
     *   Mode                     = NORMAL
     *
     * @param[out] config Configuration structure to populate.
     *
     * @return BME280_OK on success; error code otherwise.
     */
    BME280_Status_t BME280_GetDefaultConfig(BME280_Config_t *config);

    /**
     * @brief Initialize and verify a BME280 device.
     *
     * Expected chip ID is 0x60.
     *
     * @param[out] handle      Device handle.
     * @param[in]  bus         Platform I2C and time callbacks.
     * @param[in]  i2c_address Unshifted 7-bit address: 0x76 or 0x77.
     *
     * @return BME280_OK on success; error code otherwise.
     *
     * @details Reads chip ID, resets the device, loads factory calibration and
     *          applies the default configuration. Does not wait for the first
     *          normal-mode sample. A later ReadData() can return NOT_READY.
     *          Valid arguments reset the supplied handle, including on re-init.
     *          Invalid arguments leave the handle unchanged. If initialization
     *          fails after starting, retry Init() before reading/configuring.
     */
    BME280_Status_t BME280_InitWithBus(BME280_Handle_t *handle, const BME280_Bus_t *bus,
                                       uint8_t i2c_address);

    /**
     * @brief Apply measurement and operating settings.
     * @details All three oversampling settings must be X1..X16. Sleep is allowed,
     *          but ReadData() rejects sleep mode. Forced configuration leaves the
     *          hardware asleep until ReadData() triggers a conversion.
     *          Parameter errors leave the existing configuration intact. A bus
     *          error/timeout during configuration invalidates the handle because
     *          hardware settings may be partially updated; recover with Init().
     *          This blocking operation may wait for an active conversion.
     *
     * @param[in,out] handle Initialized device handle.
     * @param[in]     config Desired configuration.
     *
     * @return BME280_OK on success; error code otherwise.
     */
    BME280_Status_t BME280_Configure(BME280_Handle_t *handle, const BME280_Config_t *config);

    /**
     * @brief Read and compensate temperature, pressure and humidity.
     *
     * @param[in,out] handle Initialized device handle.
     * @param[out]    data   Output measurement structure.
     *
     * @return BME280_OK on success; error code otherwise.
     *
     * @note Output values are valid only when BME280_OK is returned.
     * @note Forced mode must trigger a measurement and wait for completion.
     * @note Normal mode waits for an active conversion and reads the latest
     *       completed measurement. Repeated calls can return the same sample;
     *       success does not promise a sample newer than the previous call.
     * @note NOT_READY means at least one raw channel contains the sensor's
     *       reset/skipped marker. Retry after a measurement interval.
     * @note This is a blocking API. Forced mode delays by the estimated conversion
     *       time (about 114 ms at X16 on all channels), then polls completion.
     *       Polling has a 200 ms budget; individual I2C transfers have a 100 ms
     *       limit. These are not a single end-to-end call deadline.
     * @note On failure, *data is unchanged. Sleep mode returns INVALID_PARAM.
     */
    BME280_Status_t BME280_ReadData(BME280_Handle_t *handle, BME280_Data_t *data);

#ifdef __cplusplus
}
#endif

#endif /* BME280_H */
