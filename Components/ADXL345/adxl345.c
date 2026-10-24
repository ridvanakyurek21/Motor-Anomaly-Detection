/** @file adxl345.c @brief ADXL345 register protocol and conversion logic. */
#include "adxl345.h"
#include <stddef.h>
#include <string.h>

#define REG_DEVID 0x00U
#define REG_OFSX 0x1EU
#define REG_BW_RATE 0x2CU
#define REG_POWER_CTL 0x2DU
#define REG_INT_ENABLE 0x2EU
#define REG_INT_MAP 0x2FU
#define REG_INT_SOURCE 0x30U
#define REG_DATA_FORMAT 0x31U
#define REG_DATAX0 0x32U
#define REG_FIFO_CTL 0x38U
#define REG_FIFO_STATUS 0x39U
#define INT_SUPPORTED 0x83U
#define POWER_MEASURE 0x08U
#define FORMAT_FULL_RES 0x08U
#define FORMAT_SELFTEST 0x80U
#define FORMAT_INVERT 0x20U

static ADXL345_Status_t CheckHandle(const ADXL345_Handle_t *handle)
{
    if (handle == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    if ((handle->initialized == 0U) || (handle->bus.read == NULL) || (handle->bus.write == NULL))
        return ADXL345_ERROR_NOT_INITIALIZED;
    return ADXL345_OK;
}

static ADXL345_Status_t Read(const ADXL345_Handle_t *h, uint8_t reg, uint8_t *data, uint16_t length)
{
    return h->bus.read(h->bus.context, h->i2c_address, reg, data, length);
}

static ADXL345_Status_t Write(const ADXL345_Handle_t *h, uint8_t reg, const uint8_t *data,
                              uint16_t length)
{
    return h->bus.write(h->bus.context, h->i2c_address, reg, data, length);
}

static ADXL345_Status_t WriteByte(const ADXL345_Handle_t *h, uint8_t reg, uint8_t value)
{
    return Write(h, reg, &value, 1U);
}

static ADXL345_Status_t Verify(const ADXL345_Handle_t *h, uint8_t reg, uint8_t expected)
{
    uint8_t value = 0U;
    ADXL345_Status_t result = Read(h, reg, &value, 1U);
    if (result != ADXL345_OK)
        return result;
    return (value == expected) ? ADXL345_OK : ADXL345_ERROR_VERIFY;
}

static ADXL345_Status_t ValidateConfig(const ADXL345_Config_t *c, ADXL345_Rate_t max_rate)
{
    /* Unsigned casts reject negative enum values as well as large values. */
    if (((unsigned int)c->range > (unsigned int)ADXL345_RANGE_16G) ||
        ((unsigned int)c->data_rate > (unsigned int)max_rate) ||
        ((unsigned int)c->fifo_mode > (unsigned int)ADXL345_FIFO_STREAM) ||
        (c->full_resolution > 1U) || (c->measurement > 1U) || (c->interrupt_active_low > 1U) ||
        (c->self_test > 1U) || ((c->interrupt_enable & (uint8_t)~INT_SUPPORTED) != 0U) ||
        ((c->interrupt_map & (uint8_t)~INT_SUPPORTED) != 0U))
        return ADXL345_ERROR_INVALID_PARAM;

    if (c->fifo_mode == ADXL345_FIFO_BYPASS)
    {
        if ((c->fifo_watermark != 0U) || ((c->interrupt_enable & ADXL345_INT_WATERMARK) != 0U))
            return ADXL345_ERROR_INVALID_PARAM;
    }
    else if ((c->fifo_watermark == 0U) || (c->fifo_watermark > 31U))
        return ADXL345_ERROR_INVALID_PARAM;

    if ((c->self_test != 0U) && (c->data_rate < ADXL345_RATE_100_HZ))
        return ADXL345_ERROR_INVALID_PARAM;
    return ADXL345_OK;
}

static int16_t DecodeS16(const uint8_t *data)
{
    uint16_t value = (uint16_t)((uint16_t)data[0] | ((uint16_t)data[1] << 8U));
    return (value <= 0x7FFFU) ? (int16_t)value : (int16_t)((int32_t)value - 65536L);
}

static ADXL345_Status_t FifoCount(const ADXL345_Handle_t *h, uint8_t *count)
{
    uint8_t value = 0U;
    ADXL345_Status_t result = Read(h, REG_FIFO_STATUS, &value, 1U);
    if (result != ADXL345_OK)
        return result;
    value &= 0x3FU;
    if (value > 32U)
        return ADXL345_ERROR_DATA;
    *count = value;
    return ADXL345_OK;
}

ADXL345_Status_t ADXL345_GetDefaultConfig(ADXL345_Config_t *config)
{
    if (config == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    /* Clear padding too, for deterministic diagnostics/copies. */
    (void)memset(config, 0, sizeof(*config));
    config->range = ADXL345_RANGE_2G;
    config->data_rate = ADXL345_RATE_100_HZ;
    config->fifo_mode = ADXL345_FIFO_STREAM;
    config->full_resolution = 1U;
    config->measurement = 1U;
    config->fifo_watermark = 16U;
    return ADXL345_OK;
}

ADXL345_Status_t ADXL345_Init(ADXL345_Handle_t *handle, const ADXL345_Bus_t *bus,
                              uint8_t i2c_address)
{
    ADXL345_Bus_t saved_bus;
    ADXL345_Config_t config;
    ADXL345_Status_t result;

    if ((handle == NULL) || (bus == NULL))
        return ADXL345_ERROR_NULL_POINTER;
    if ((bus->read == NULL) || (bus->write == NULL) || (bus->max_rate < ADXL345_RATE_100_HZ) ||
        ((unsigned int)bus->max_rate > (unsigned int)ADXL345_RATE_800_HZ) ||
        ((i2c_address != ADXL345_I2C_ADDR_PRIMARY) && (i2c_address != ADXL345_I2C_ADDR_SECONDARY)))
        return ADXL345_ERROR_INVALID_PARAM;

    saved_bus = *bus; /* Re-init with &handle->bus is explicitly supported. */
    (void)memset(handle, 0, sizeof(*handle));
    handle->bus = saved_bus;
    handle->i2c_address = i2c_address;
    result = Read(handle, REG_DEVID, &handle->chip_id, 1U);
    if (result != ADXL345_OK)
        return result;
    if (handle->chip_id != ADXL345_CHIP_ID)
        return ADXL345_ERROR_DEVICE_NOT_FOUND;

    (void)ADXL345_GetDefaultConfig(&config);
    handle->initialized = 1U;
    return ADXL345_Configure(handle, &config);
}

ADXL345_Status_t ADXL345_Configure(ADXL345_Handle_t *handle, const ADXL345_Config_t *config)
{
    ADXL345_Status_t result;
    ADXL345_Config_t requested;
    uint8_t discard[6];
    uint8_t offsets[3];
    uint8_t format;
    uint8_t fifo;
    uint8_t power;

    if (config == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    result = CheckHandle(handle);
    if (result != ADXL345_OK)
        return result;
    requested = *config; /* Safe even when config is &handle->config. */
    result = ValidateConfig(&requested, handle->bus.max_rate);
    if (result != ADXL345_OK)
        return result;

    format = (uint8_t)((uint8_t)requested.range |
                       ((requested.full_resolution != 0U) ? FORMAT_FULL_RES : 0U) |
                       ((requested.interrupt_active_low != 0U) ? FORMAT_INVERT : 0U) |
                       ((requested.self_test != 0U) ? FORMAT_SELFTEST : 0U));
    fifo = (uint8_t)(((uint32_t)requested.fifo_mode << 6U) | requested.fifo_watermark);
    power = (requested.measurement != 0U) ? POWER_MEASURE : 0U;
    offsets[0] = (uint8_t)requested.offset_x;
    offsets[1] = (uint8_t)requested.offset_y;
    offsets[2] = (uint8_t)requested.offset_z;

    /* Once hardware changes start, consider state invalid until all readbacks
     * pass. A partial bus write is not assumed to be reversible. */
    handle->initialized = 0U;
    result = WriteByte(handle, REG_INT_ENABLE, 0U);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_INT_ENABLE, 0U);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_POWER_CTL, 0U);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_POWER_CTL, 0U);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_FIFO_CTL, 0U);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_FIFO_CTL, 0U);
    if (result != ADXL345_OK)
        return result;
    result = Read(handle, REG_DATAX0, discard, (uint16_t)sizeof(discard));
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_BW_RATE, (uint8_t)requested.data_rate);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_DATA_FORMAT, format);
    if (result != ADXL345_OK)
        return result;
    result = Write(handle, REG_OFSX, offsets, (uint16_t)sizeof(offsets));
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_FIFO_CTL, fifo);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_INT_MAP, requested.interrupt_map);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_INT_ENABLE, requested.interrupt_enable);
    if (result != ADXL345_OK)
        return result;

    /* Verify the data format before enabling measurements. */
    result = Verify(handle, REG_BW_RATE, (uint8_t)requested.data_rate);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_DATA_FORMAT, format);
    if (result != ADXL345_OK)
        return result;
    for (uint8_t i = 0U; i < 3U; ++i)
    {
        result = Verify(handle, (uint8_t)(REG_OFSX + i), offsets[i]);
        if (result != ADXL345_OK)
            return result;
    }
    result = Verify(handle, REG_FIFO_CTL, fifo);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_INT_MAP, requested.interrupt_map);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_INT_ENABLE, requested.interrupt_enable);
    if (result != ADXL345_OK)
        return result;
    result = WriteByte(handle, REG_POWER_CTL, power);
    if (result != ADXL345_OK)
        return result;
    result = Verify(handle, REG_POWER_CTL, power);
    if (result != ADXL345_OK)
        return result;

    handle->config = requested;
    handle->initialized = 1U;
    return ADXL345_OK;
}

ADXL345_Status_t ADXL345_ReadRaw(ADXL345_Handle_t *handle, ADXL345_RawData_t *raw)
{
    ADXL345_Status_t result;
    uint8_t available = 0U;
    uint8_t bytes[6];
    ADXL345_RawData_t sample;

    if (raw == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    result = CheckHandle(handle);
    if (result != ADXL345_OK)
        return result;
    if (handle->config.measurement == 0U)
        return ADXL345_ERROR_STANDBY;

    if (handle->config.fifo_mode == ADXL345_FIFO_BYPASS)
    {
        result = Read(handle, REG_INT_SOURCE, &available, 1U);
        available &= ADXL345_INT_DATA_READY;
    }
    else
    {
        result = FifoCount(handle, &available);
    }
    if (result != ADXL345_OK)
        return result;
    if (available == 0U)
        return ADXL345_ERROR_NOT_READY;

    result = Read(handle, REG_DATAX0, bytes, (uint16_t)sizeof(bytes));
    if (result != ADXL345_OK)
        return result;
    sample.x = DecodeS16(&bytes[0]);
    sample.y = DecodeS16(&bytes[2]);
    sample.z = DecodeS16(&bytes[4]);
    *raw = sample;
    return ADXL345_OK;
}

ADXL345_Status_t ADXL345_ConvertRaw(const ADXL345_Handle_t *handle, const ADXL345_RawData_t *raw,
                                    ADXL345_Data_t *data)
{
    ADXL345_Status_t result;
    ADXL345_Data_t sample;
    float scale = 1.0f / 256.0f;

    if ((raw == NULL) || (data == NULL))
        return ADXL345_ERROR_NULL_POINTER;
    result = CheckHandle(handle);
    if (result != ADXL345_OK)
        return result;
    if (handle->config.full_resolution == 0U)
        scale *= (float)(1UL << (unsigned int)handle->config.range);

    sample.raw = *raw;
    sample.x_g = (float)raw->x * scale;
    sample.y_g = (float)raw->y * scale;
    sample.z_g = (float)raw->z * scale;
    sample.x_ms2 = sample.x_g * ADXL345_STANDARD_GRAVITY;
    sample.y_ms2 = sample.y_g * ADXL345_STANDARD_GRAVITY;
    sample.z_ms2 = sample.z_g * ADXL345_STANDARD_GRAVITY;
    *data = sample;
    return ADXL345_OK;
}

ADXL345_Status_t ADXL345_ReadData(ADXL345_Handle_t *handle, ADXL345_Data_t *data)
{
    ADXL345_RawData_t raw;
    ADXL345_Status_t result;
    if (data == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    result = ADXL345_ReadRaw(handle, &raw);
    if (result != ADXL345_OK)
        return result;
    return ADXL345_ConvertRaw(handle, &raw, data);
}

ADXL345_Status_t ADXL345_ReadStatus(ADXL345_Handle_t *handle, ADXL345_DeviceStatus_t *status)
{
    ADXL345_DeviceStatus_t snapshot;
    ADXL345_Status_t result;
    if (status == NULL)
        return ADXL345_ERROR_NULL_POINTER;
    result = CheckHandle(handle);
    if (result != ADXL345_OK)
        return result;
    result = Read(handle, REG_INT_SOURCE, &snapshot.interrupt_source, 1U);
    if (result != ADXL345_OK)
        return result;
    result = FifoCount(handle, &snapshot.fifo_samples);
    if (result != ADXL345_OK)
        return result;
    *status = snapshot;
    return ADXL345_OK;
}
