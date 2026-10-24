/**
 ******************************************************************************
 * @file    bme280.c
 * @brief   Portable I2C driver core for Bosch BME280.
 *
 * Supports BME280 chip ID 0x60 and reads compensated temperature,
 * pressure and relative humidity measurements.
 *
 * Public API is declared in bme280.h.
 ******************************************************************************
 */

#include "bme280.h"

#include <string.h>
#include <stddef.h>

/* Private constants -------------------------------------------------------- */
#define BME280_I2C_TIMEOUT_MS 100U
#define BME280_NVM_TIMEOUT_MS 100U
#define BME280_MEAS_TIMEOUT_MS 200U
#define BME280_CALIB_TP_LENGTH 24U
#define BME280_CALIB_H_LENGTH 7U
#define BME280_RAW_DATA_LENGTH 8U
#define BME280_STATUS_IM_UPDATE 0x01U
#define BME280_STATUS_MEASURING 0x08U
#define BME280_RESET_DELAY_MS 2U

/* Private function prototypes --------------------------------------------- */
static BME280_Status_t BME280_ReadRegisters(BME280_Handle_t *handle, uint8_t reg, uint8_t *data,
                                            uint16_t length);
static BME280_Status_t BME280_WriteRegister(BME280_Handle_t *handle, uint8_t reg, uint8_t value);
static uint16_t BME280_ReadU16LE(const uint8_t *data);
static int16_t BME280_ReadS16LE(const uint8_t *data);
static int16_t BME280_SignExtend12(uint16_t value);
static int8_t BME280_ReadS8(const uint8_t value);
static BME280_Status_t BME280_WaitForStatusClear(BME280_Handle_t *handle, uint8_t mask,
                                                 uint32_t timeout_ms);
static BME280_Status_t BME280_WaitForNVM(BME280_Handle_t *handle);
static BME280_Status_t BME280_WaitForMeasurementComplete(BME280_Handle_t *handle,
                                                         uint32_t timeout_ms);
static uint8_t BME280_GetOversamplingMultiplier(BME280_Oversampling_t oversampling);
static uint32_t BME280_GetMeasurementTimeMs(const BME280_Config_t *config);
static BME280_Status_t BME280_ValidateConfig(const BME280_Config_t *config);
static BME280_Status_t BME280_ReadCalibration(BME280_Handle_t *handle);
static float BME280_CompensateTemperature(BME280_Handle_t *handle, uint32_t adc_temperature);
static BME280_Status_t BME280_CompensatePressure(BME280_Handle_t *handle, uint32_t adc_pressure,
                                                 float *pressure_pa);
static float BME280_CompensateHumidity(BME280_Handle_t *handle, uint16_t adc_humidity);

/* Private platform helpers ------------------------------------------------- */
static BME280_Status_t BME280_ReadRegisters(BME280_Handle_t *handle, uint8_t reg, uint8_t *data,
                                            uint16_t length)
{
    if ((handle == NULL) || (data == NULL))
        return BME280_ERROR_NULL_POINTER;
    if (length == 0U)
        return BME280_ERROR_INVALID_PARAM;
    if (handle->bus.read == NULL)
        return BME280_ERROR_NOT_INITIALIZED;
    return handle->bus.read(handle->bus.context, handle->i2c_address, reg, data, length,
                            BME280_I2C_TIMEOUT_MS);
}

static BME280_Status_t BME280_WriteRegister(BME280_Handle_t *handle, uint8_t reg, uint8_t value)
{
    if (handle == NULL)
        return BME280_ERROR_NULL_POINTER;
    if (handle->bus.write == NULL)
        return BME280_ERROR_NOT_INITIALIZED;
    return handle->bus.write(handle->bus.context, handle->i2c_address, reg, &value, 1U,
                             BME280_I2C_TIMEOUT_MS);
}

static uint16_t BME280_ReadU16LE(const uint8_t *data)
{
    return (uint16_t)((uint16_t)data[0] | ((uint16_t)data[1] << 8U));
}

static int16_t BME280_ReadS16LE(const uint8_t *data)
{
    uint16_t raw = BME280_ReadU16LE(data);

    if (raw <= 0x7FFFU)
    {
        return (int16_t)raw;
    }

    return (int16_t)((int32_t)raw - 65536L);
}

/* Sign-extend a 12-bit, two's-complement calibration coefficient. */
static int16_t BME280_SignExtend12(uint16_t value)
{
    value &= 0x0FFFU;

    if (value <= 0x07FFU)
    {
        return (int16_t)value;
    }

    return (int16_t)((int32_t)value - 4096L);
}

static int8_t BME280_ReadS8(const uint8_t value)
{
    if (value <= 0x7FU)
    {
        return (int8_t)value;
    }

    return (int8_t)((int16_t)value - 256);
}

/* Poll with a shared time budget, including each I2C transaction. The
 * caller must provide a running HAL tick; unsigned subtraction handles wrap.
 * Scheduling and HAL tick granularity can still add a small timing overrun. */
static BME280_Status_t BME280_WaitForStatusClear(BME280_Handle_t *handle, uint8_t mask,
                                                 uint32_t timeout_ms)
{
    uint32_t start_tick = handle->bus.get_tick(handle->bus.context);

    for (;;)
    {
        uint8_t status_register = 0U;
        uint32_t elapsed = handle->bus.get_tick(handle->bus.context) - start_tick;
        uint32_t remaining;
        BME280_Status_t result;

        if (elapsed >= timeout_ms)
        {
            return BME280_ERROR_TIMEOUT;
        }

        remaining = timeout_ms - elapsed;
        if (remaining > BME280_I2C_TIMEOUT_MS)
        {
            remaining = BME280_I2C_TIMEOUT_MS;
        }

        result = handle->bus.read(handle->bus.context, handle->i2c_address, BME280_REG_STATUS,
                                  &status_register, 1U, remaining);
        if (result != BME280_OK)
        {
            return result;
        }

        if ((handle->bus.get_tick(handle->bus.context) - start_tick) >= timeout_ms)
        {
            return BME280_ERROR_TIMEOUT;
        }

        if ((status_register & mask) == 0U)
        {
            return BME280_OK;
        }

        handle->bus.delay_ms(handle->bus.context, 1U);
    }
}

static BME280_Status_t BME280_WaitForNVM(BME280_Handle_t *handle)
{
    return BME280_WaitForStatusClear(handle, BME280_STATUS_IM_UPDATE, BME280_NVM_TIMEOUT_MS);
}

static BME280_Status_t BME280_WaitForMeasurementComplete(BME280_Handle_t *handle,
                                                         uint32_t timeout_ms)
{
    return BME280_WaitForStatusClear(handle, BME280_STATUS_MEASURING, timeout_ms);
}

/* Configuration and calibration ------------------------------------------- */
static uint8_t BME280_GetOversamplingMultiplier(BME280_Oversampling_t oversampling)
{
    switch (oversampling)
    {
    case BME280_OVERSAMPLING_X1:
        return 1U;
    case BME280_OVERSAMPLING_X2:
        return 2U;
    case BME280_OVERSAMPLING_X4:
        return 4U;
    case BME280_OVERSAMPLING_X8:
        return 8U;
    case BME280_OVERSAMPLING_X16:
        return 16U;
    case BME280_OVERSAMPLING_SKIPPED:
    default:
        return 0U;
    }
}

static uint32_t BME280_GetMeasurementTimeMs(const BME280_Config_t *config)
{
    uint32_t time_us = 1250U;
    uint8_t t = BME280_GetOversamplingMultiplier(config->temperature_oversampling);
    uint8_t p = BME280_GetOversamplingMultiplier(config->pressure_oversampling);
    uint8_t h = BME280_GetOversamplingMultiplier(config->humidity_oversampling);

    /* Datasheet timing estimate for temperature, pressure and humidity. */
    time_us += 2300U * (uint32_t)t;
    time_us += 2300U * (uint32_t)p + 575U;
    time_us += 2300U * (uint32_t)h + 575U;

    return (time_us + 999U) / 1000U;
}

static BME280_Status_t BME280_ValidateConfig(const BME280_Config_t *config)
{
    if (config == NULL)
    {
        return BME280_ERROR_NULL_POINTER;
    }

    /* This API returns all three measurements, so none can be skipped. */
    if ((BME280_GetOversamplingMultiplier(config->temperature_oversampling) == 0U) ||
        (BME280_GetOversamplingMultiplier(config->pressure_oversampling) == 0U) ||
        (BME280_GetOversamplingMultiplier(config->humidity_oversampling) == 0U))
    {
        return BME280_ERROR_INVALID_PARAM;
    }

    switch (config->filter)
    {
    case BME280_FILTER_OFF:
    case BME280_FILTER_X2:
    case BME280_FILTER_X4:
    case BME280_FILTER_X8:
    case BME280_FILTER_X16:
        break;
    default:
        return BME280_ERROR_INVALID_PARAM;
    }

    switch (config->standby_time)
    {
    case BME280_STANDBY_0_5_MS:
    case BME280_STANDBY_62_5_MS:
    case BME280_STANDBY_125_MS:
    case BME280_STANDBY_250_MS:
    case BME280_STANDBY_500_MS:
    case BME280_STANDBY_1000_MS:
    case BME280_STANDBY_10_MS:
    case BME280_STANDBY_20_MS:
        break;
    default:
        return BME280_ERROR_INVALID_PARAM;
    }

    switch (config->mode)
    {
    case BME280_MODE_SLEEP:
    case BME280_MODE_FORCED:
    case BME280_MODE_NORMAL:
        break;
    default:
        return BME280_ERROR_INVALID_PARAM;
    }

    return BME280_OK;
}

static BME280_Status_t BME280_ReadCalibration(BME280_Handle_t *handle)
{
    uint8_t calib_tp[BME280_CALIB_TP_LENGTH];
    uint8_t calib_h[BME280_CALIB_H_LENGTH];
    uint8_t calib_h1 = 0U;
    BME280_Status_t result;

    result =
        BME280_ReadRegisters(handle, BME280_REG_CALIB_TP_START, calib_tp, BME280_CALIB_TP_LENGTH);
    if (result != BME280_OK)
    {
        return result;
    }

    /* T1..T3 and P1..P9 are stored consecutively from 0x88. */
    handle->calibration.dig_T1 = BME280_ReadU16LE(&calib_tp[0]);
    handle->calibration.dig_T2 = BME280_ReadS16LE(&calib_tp[2]);
    handle->calibration.dig_T3 = BME280_ReadS16LE(&calib_tp[4]);
    handle->calibration.dig_P1 = BME280_ReadU16LE(&calib_tp[6]);
    handle->calibration.dig_P2 = BME280_ReadS16LE(&calib_tp[8]);
    handle->calibration.dig_P3 = BME280_ReadS16LE(&calib_tp[10]);
    handle->calibration.dig_P4 = BME280_ReadS16LE(&calib_tp[12]);
    handle->calibration.dig_P5 = BME280_ReadS16LE(&calib_tp[14]);
    handle->calibration.dig_P6 = BME280_ReadS16LE(&calib_tp[16]);
    handle->calibration.dig_P7 = BME280_ReadS16LE(&calib_tp[18]);
    handle->calibration.dig_P8 = BME280_ReadS16LE(&calib_tp[20]);
    handle->calibration.dig_P9 = BME280_ReadS16LE(&calib_tp[22]);

    /* dig_H1 is at 0xA1, separated from the T/P coefficient block. */
    result = BME280_ReadRegisters(handle, BME280_REG_CALIB_H1, &calib_h1, 1U);
    if (result != BME280_OK)
    {
        return result;
    }
    handle->calibration.dig_H1 = calib_h1;

    /* H2..H6 are stored at 0xE1..0xE7. */
    result = BME280_ReadRegisters(handle, BME280_REG_CALIB_H_START, calib_h, BME280_CALIB_H_LENGTH);
    if (result != BME280_OK)
    {
        return result;
    }

    handle->calibration.dig_H2 = BME280_ReadS16LE(&calib_h[0]);
    handle->calibration.dig_H3 = calib_h[2];
    handle->calibration.dig_H4 = BME280_SignExtend12(
        (uint16_t)(((uint32_t)calib_h[3] << 4U) | ((uint32_t)calib_h[4] & 0x0FU)));
    handle->calibration.dig_H5 = BME280_SignExtend12(
        (uint16_t)(((uint32_t)calib_h[5] << 4U) | ((uint32_t)calib_h[4] >> 4U)));
    handle->calibration.dig_H6 = BME280_ReadS8(calib_h[6]);

    /* P1 is a divisor in pressure compensation and must not be zero. */
    if ((handle->calibration.dig_P1 == 0U) || (handle->calibration.dig_T1 == 0U))
    {
        return BME280_ERROR_CALIBRATION;
    }

    return BME280_OK;
}

/* Compensation algorithms -------------------------------------------------- */
static float BME280_CompensateTemperature(BME280_Handle_t *handle, uint32_t adc_temperature)
{
    const BME280_Calibration_t *c = &handle->calibration;
    int64_t var1;
    int64_t var2;
    int64_t delta;
    int64_t temperature_centi;

    var1 =
        ((((int64_t)(adc_temperature >> 3U) - ((int64_t)c->dig_T1 * 2LL)) * (int64_t)c->dig_T2) >>
         11U);

    delta = (int64_t)(adc_temperature >> 4U) - (int64_t)c->dig_T1;
    var2 = (((delta * delta) >> 12U) * (int64_t)c->dig_T3) >> 14U;

    handle->t_fine = (int32_t)(var1 + var2);
    temperature_centi = (((int64_t)handle->t_fine * 5LL) + 128LL) >> 8U;

    return (float)temperature_centi / 100.0f;
}

static BME280_Status_t BME280_CompensatePressure(BME280_Handle_t *handle, uint32_t adc_pressure,
                                                 float *pressure_pa)
{
    const BME280_Calibration_t *c = &handle->calibration;
    int64_t var1;
    int64_t var2;
    int64_t pressure;

    if (pressure_pa == NULL)
    {
        return BME280_ERROR_NULL_POINTER;
    }

    if (c->dig_P1 == 0U)
    {
        return BME280_ERROR_CALIBRATION;
    }

    var1 = (int64_t)handle->t_fine - 128000LL;
    var2 = var1 * var1 * (int64_t)c->dig_P6;
    var2 += (var1 * (int64_t)c->dig_P5) * 131072LL;
    var2 += (int64_t)c->dig_P4 * 34359738368LL;

    var1 = ((var1 * var1 * (int64_t)c->dig_P3) >> 8U) + ((var1 * (int64_t)c->dig_P2) * 4096LL);

    var1 = ((((1LL << 47U) + var1) * (int64_t)c->dig_P1) >> 33U);

    if (var1 == 0LL)
    {
        return BME280_ERROR_CALIBRATION;
    }

    pressure = (((1048576LL - (int64_t)adc_pressure) * 2147483648LL) - var2);
    pressure = (pressure * 3125LL) / var1;

    var1 = ((int64_t)c->dig_P9 * (pressure >> 13U) * (pressure >> 13U)) >> 25U;
    var2 = ((int64_t)c->dig_P8 * pressure) >> 19U;
    pressure = ((pressure + var1 + var2) >> 8U) + ((int64_t)c->dig_P7 * 16LL);

    if (pressure <= 0LL)
    {
        return BME280_ERROR_CALIBRATION;
    }

    /* The compensated value is in Q24.8 format: convert to Pascals. */
    *pressure_pa = (float)pressure / 256.0f;
    return BME280_OK;
}

static float BME280_CompensateHumidity(BME280_Handle_t *handle, uint16_t adc_humidity)
{
    const BME280_Calibration_t *c = &handle->calibration;
    int64_t var_h;
    int64_t var1;
    int64_t inner1;
    int64_t inner2;
    int64_t inner3;
    int64_t inner4;

    var_h = (int64_t)handle->t_fine - 76800LL;

    var1 = (((((int64_t)adc_humidity * 16384LL) - ((int64_t)c->dig_H4 * 1048576LL) -
              ((int64_t)c->dig_H5 * var_h)) +
             16384LL) >>
            15U);

    inner1 = (var_h * (int64_t)c->dig_H6) >> 10U;
    inner2 = ((var_h * (int64_t)c->dig_H3) >> 11U) + 32768LL;
    inner3 = ((inner1 * inner2) >> 10U) + 2097152LL;
    inner4 = ((inner3 * (int64_t)c->dig_H2) + 8192LL) >> 14U;

    var1 *= inner4;
    var_h = var1 - (((((var1 >> 15U) * (var1 >> 15U)) >> 7U) * (int64_t)c->dig_H1) >> 4U);

    if (var_h < 0LL)
    {
        var_h = 0LL;
    }
    else if (var_h > 419430400LL)
    {
        var_h = 419430400LL;
    }

    /* Internal result is Q22.10 after shifting by 12 bits. */
    return (float)var_h / 4194304.0f;
}

/* Public API ---------------------------------------------------------------- */
BME280_Status_t BME280_GetDefaultConfig(BME280_Config_t *config)
{
    if (config == NULL)
    {
        return BME280_ERROR_NULL_POINTER;
    }

    config->temperature_oversampling = BME280_OVERSAMPLING_X1;
    config->pressure_oversampling = BME280_OVERSAMPLING_X1;
    config->humidity_oversampling = BME280_OVERSAMPLING_X1;
    config->filter = BME280_FILTER_OFF;
    config->standby_time = BME280_STANDBY_1000_MS;
    config->mode = BME280_MODE_NORMAL;

    return BME280_OK;
}

BME280_Status_t BME280_InitWithBus(BME280_Handle_t *handle, const BME280_Bus_t *bus,
                                   uint8_t i2c_address)
{
    BME280_Status_t result;
    uint8_t chip_id = 0U;
    BME280_Config_t default_config;
    BME280_Bus_t saved_bus;

    if ((handle == NULL) || (bus == NULL))
    {
        return BME280_ERROR_NULL_POINTER;
    }

    if ((i2c_address != BME280_I2C_ADDR_PRIMARY) && (i2c_address != BME280_I2C_ADDR_SECONDARY))
    {
        return BME280_ERROR_INVALID_PARAM;
    }

    if ((bus->read == NULL) || (bus->write == NULL) || (bus->get_tick == NULL) ||
        (bus->delay_ms == NULL))
    {
        return BME280_ERROR_INVALID_PARAM;
    }

    saved_bus = *bus; /* Allow reinitialization using &handle->bus. */
    (void)memset(handle, 0, sizeof(*handle));
    handle->bus = saved_bus;
    handle->i2c = saved_bus.context;
    handle->i2c_address = i2c_address;
    handle->initialized = 0U;

    /* Read and validate chip ID before attempting sensor configuration. */
    result = BME280_ReadRegisters(handle, BME280_REG_CHIP_ID, &chip_id, 1U);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    handle->chip_id = chip_id;
    if (chip_id != BME280_CHIP_ID)
    {
        handle->i2c = NULL;
        return BME280_ERROR_DEVICE_NOT_FOUND;
    }

    /* Soft reset, then wait for the calibration NVM copy. */
    result = BME280_WriteRegister(handle, BME280_REG_RESET, BME280_REG_SOFT_RESET_VALUE);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    handle->bus.delay_ms(handle->bus.context, BME280_RESET_DELAY_MS);

    result = BME280_WaitForNVM(handle);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    /* Confirm that the part still identifies as BME280 after reset. */
    result = BME280_ReadRegisters(handle, BME280_REG_CHIP_ID, &chip_id, 1U);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    handle->chip_id = chip_id;
    if (chip_id != BME280_CHIP_ID)
    {
        handle->i2c = NULL;
        return BME280_ERROR_DEVICE_NOT_FOUND;
    }

    result = BME280_ReadCalibration(handle);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    result = BME280_GetDefaultConfig(&default_config);
    if (result != BME280_OK)
    {
        handle->i2c = NULL;
        return result;
    }

    /* Configure() requires a valid handle, so set it before the call. */
    handle->initialized = 1U;
    result = BME280_Configure(handle, &default_config);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    return BME280_OK;
}

BME280_Status_t BME280_Configure(BME280_Handle_t *handle, const BME280_Config_t *config)
{
    BME280_Status_t result;
    uint8_t ctrl_meas_sleep;
    uint8_t ctrl_hum;
    uint8_t config_reg;
    uint8_t hardware_mode;

    if ((handle == NULL) || (config == NULL))
    {
        return BME280_ERROR_NULL_POINTER;
    }

    if ((handle->bus.read == NULL) || (handle->bus.write == NULL) ||
        (handle->bus.get_tick == NULL) || (handle->bus.delay_ms == NULL) ||
        (handle->initialized == 0U))
    {
        return BME280_ERROR_NOT_INITIALIZED;
    }

    result = BME280_ValidateConfig(config);
    if (result != BME280_OK)
    {
        return result;
    }

    /* First put sensor into sleep mode before updating CONFIG. */
    ctrl_meas_sleep = (uint8_t)(((uint8_t)config->temperature_oversampling << 5U) |
                                ((uint8_t)config->pressure_oversampling << 2U) | BME280_MODE_SLEEP);

    result = BME280_WriteRegister(handle, BME280_REG_CTRL_MEAS, ctrl_meas_sleep);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    result = BME280_WaitForMeasurementComplete(handle, BME280_MEAS_TIMEOUT_MS);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    config_reg = (uint8_t)(((uint8_t)config->standby_time << 5U) | ((uint8_t)config->filter << 2U));
    result = BME280_WriteRegister(handle, BME280_REG_CONFIG, config_reg);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    /* BME280 requires CTRL_HUM to be written before CTRL_MEAS. */
    ctrl_hum = (uint8_t)config->humidity_oversampling;
    result = BME280_WriteRegister(handle, BME280_REG_CTRL_HUM, ctrl_hum);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    hardware_mode = (uint8_t)config->mode;
    if (config->mode == BME280_MODE_FORCED)
    {
        /* Forced mode is triggered on demand in BME280_ReadData(). */
        hardware_mode = BME280_MODE_SLEEP;
    }

    ctrl_meas_sleep = (uint8_t)(((uint8_t)config->temperature_oversampling << 5U) |
                                ((uint8_t)config->pressure_oversampling << 2U) | hardware_mode);

    result = BME280_WriteRegister(handle, BME280_REG_CTRL_MEAS, ctrl_meas_sleep);
    if (result != BME280_OK)
    {
        handle->initialized = 0U;
        return result;
    }

    handle->config = *config;
    return BME280_OK;
}

BME280_Status_t BME280_ReadData(BME280_Handle_t *handle, BME280_Data_t *data)
{
    BME280_Status_t result;
    uint8_t raw_data[BME280_RAW_DATA_LENGTH];
    uint8_t ctrl_meas;
    uint32_t adc_pressure;
    uint32_t adc_temperature;
    uint16_t adc_humidity;
    float temperature_c;
    float pressure_pa;
    float humidity_percent;
    BME280_Data_t measurement;

    if ((handle == NULL) || (data == NULL))
    {
        return BME280_ERROR_NULL_POINTER;
    }

    if ((handle->bus.read == NULL) || (handle->bus.write == NULL) ||
        (handle->bus.get_tick == NULL) || (handle->bus.delay_ms == NULL) ||
        (handle->initialized == 0U))
    {
        return BME280_ERROR_NOT_INITIALIZED;
    }

    if (handle->config.mode == BME280_MODE_SLEEP)
    {
        return BME280_ERROR_INVALID_PARAM;
    }

    if (handle->config.mode == BME280_MODE_FORCED)
    {
        ctrl_meas =
            (uint8_t)(((uint8_t)handle->config.temperature_oversampling << 5U) |
                      ((uint8_t)handle->config.pressure_oversampling << 2U) | BME280_MODE_FORCED);

        result = BME280_WriteRegister(handle, BME280_REG_CTRL_MEAS, ctrl_meas);
        if (result != BME280_OK)
        {
            return result;
        }

        handle->bus.delay_ms(handle->bus.context,
                             BME280_GetMeasurementTimeMs(&handle->config) + 1U);
    }

    result = BME280_WaitForMeasurementComplete(handle, BME280_MEAS_TIMEOUT_MS);
    if (result != BME280_OK)
    {
        return result;
    }

    /* Read pressure (F7-F9), temperature (FA-FC) and humidity (FD-FE). */
    result = BME280_ReadRegisters(handle, BME280_REG_PRESS_MSB, raw_data, BME280_RAW_DATA_LENGTH);
    if (result != BME280_OK)
    {
        return result;
    }

    adc_pressure = ((uint32_t)raw_data[0] << 12U) | ((uint32_t)raw_data[1] << 4U) |
                   ((uint32_t)raw_data[2] >> 4U);

    adc_temperature = ((uint32_t)raw_data[3] << 12U) | ((uint32_t)raw_data[4] << 4U) |
                      ((uint32_t)raw_data[5] >> 4U);

    adc_humidity = (uint16_t)(((uint16_t)raw_data[6] << 8U) | (uint16_t)raw_data[7]);

    if ((adc_pressure == 0x80000U) || (adc_temperature == 0x80000U) || (adc_humidity == 0x8000U))
    {
        return BME280_ERROR_NOT_READY;
    }

    /* Temperature updates t_fine; pressure and humidity depend on it. */
    temperature_c = BME280_CompensateTemperature(handle, adc_temperature);

    result = BME280_CompensatePressure(handle, adc_pressure, &pressure_pa);
    if (result != BME280_OK)
    {
        return result;
    }

    humidity_percent = BME280_CompensateHumidity(handle, adc_humidity);

    measurement.temperature_c = temperature_c;
    measurement.pressure_pa = pressure_pa;
    measurement.humidity_percent = humidity_percent;

    /* Only publish output after every computation has succeeded. */
    *data = measurement;

    return BME280_OK;
}
