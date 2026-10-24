/**
 * @file adxl345.h
 * @brief Portable, synchronous I2C driver for Analog Devices ADXL345 (Rev. G).
 *
 * No HAL dependency, allocation, logging, global state or conversion-wait loop.
 * Calls block only inside bus callbacks. Callbacks must bound their own latency.
 * Serialize a device's API calls and all clients of a shared bus externally.
 * Do not use blocking bus callbacks from an ISR; defer acquisition to main/task.
 * One handle per physical sensor; fields are driver-managed after Init().
 * This API owns POWER_CTL, BW_RATE, DATA_FORMAT, FIFO_CTL, OFS*, INT_ENABLE and
 * INT_MAP. Do not change registers behind its back. Tap/activity/free-fall,
 * autosleep, trigger FIFO and SPI are outside this driver's supported scope.
 */
#ifndef ADXL345_H
#define ADXL345_H

#include <stdint.h>

#ifdef __cplusplus
extern "C"
{
#endif

#define ADXL345_DRIVER_VERSION_MAJOR 1U
#define ADXL345_DRIVER_VERSION_MINOR 0U
#define ADXL345_DRIVER_VERSION_PATCH 0U
#define ADXL345_CHIP_ID 0xE5U
#define ADXL345_I2C_ADDR_PRIMARY 0x53U    /* SDO = GND */
#define ADXL345_I2C_ADDR_SECONDARY 0x1DU  /* SDO = VDD I/O */
#define ADXL345_STANDARD_GRAVITY 9.80665f /* m/s^2 per g */
#define ADXL345_INT_DATA_READY 0x80U
#define ADXL345_INT_WATERMARK 0x02U
#define ADXL345_INT_OVERRUN 0x01U

    typedef enum
    {
        ADXL345_OK = 0,
        ADXL345_ERROR_NULL_POINTER = -1,
        ADXL345_ERROR_INVALID_PARAM = -2,
        ADXL345_ERROR_NOT_INITIALIZED = -3,
        ADXL345_ERROR_DEVICE_NOT_FOUND = -4,
        ADXL345_ERROR_I2C = -5,
        ADXL345_ERROR_TIMEOUT = -6,
        ADXL345_ERROR_BUSY = -7,
        ADXL345_ERROR_VERIFY = -8,
        ADXL345_ERROR_NOT_READY = -9,
        ADXL345_ERROR_STANDBY = -10,
        ADXL345_ERROR_DATA = -11
    } ADXL345_Status_t;

    typedef enum
    {
        ADXL345_RANGE_2G = 0,
        ADXL345_RANGE_4G = 1,
        ADXL345_RANGE_8G = 2,
        ADXL345_RANGE_16G = 3
    } ADXL345_Range_t;

    /* Hardware encodings. 1600/3200 Hz are deliberately excluded for I2C. */
    typedef enum
    {
        ADXL345_RATE_0_10_HZ = 0,
        ADXL345_RATE_0_20_HZ = 1,
        ADXL345_RATE_0_39_HZ = 2,
        ADXL345_RATE_0_78_HZ = 3,
        ADXL345_RATE_1_56_HZ = 4,
        ADXL345_RATE_3_13_HZ = 5,
        ADXL345_RATE_6_25_HZ = 6,
        ADXL345_RATE_12_5_HZ = 7,
        ADXL345_RATE_25_HZ = 8,
        ADXL345_RATE_50_HZ = 9,
        ADXL345_RATE_100_HZ = 10,
        ADXL345_RATE_200_HZ = 11,
        ADXL345_RATE_400_HZ = 12,
        ADXL345_RATE_800_HZ = 13
    } ADXL345_Rate_t;

    typedef enum
    {
        ADXL345_FIFO_BYPASS = 0,
        ADXL345_FIFO_FIFO = 1,  /* Stops collecting when 32 samples are stored. */
        ADXL345_FIFO_STREAM = 2 /* Keeps newest 32; oldest unread can be lost. */
    } ADXL345_FifoMode_t;

    /* address is unshifted 7-bit; read/write exactly length consecutive registers.
     * Return OK only on complete transfer. On error the buffer can be partial.
     * I2C transport (<=400 kHz) also provides the required FIFO pop timing.
     * Callbacks must not recursively call this driver on the same handle. */
    typedef ADXL345_Status_t (*ADXL345_ReadFn)(void *context, uint8_t address, uint8_t reg,
                                               uint8_t *data, uint16_t length);
    typedef ADXL345_Status_t (*ADXL345_WriteFn)(void *context, uint8_t address, uint8_t reg,
                                                const uint8_t *data, uint16_t length);

    typedef struct
    {
        void *context; /* NULL is allowed for a context-free custom adapter. */
        ADXL345_ReadFn read;
        ADXL345_WriteFn write;
        /* Transport ceiling, not a guarantee that the application drains fast enough.
         * 100 kHz I2C: at most 200 Hz; 400 kHz I2C: at most 800 Hz. */
        ADXL345_Rate_t max_rate;
    } ADXL345_Bus_t;

    typedef struct
    {
        ADXL345_Range_t range;
        ADXL345_Rate_t data_rate;
        ADXL345_FifoMode_t fifo_mode;
        uint8_t full_resolution;      /* 0=fixed 10-bit, 1=full resolution */
        uint8_t measurement;          /* 0=standby, 1=measure */
        uint8_t fifo_watermark;       /* BYPASS: 0; FIFO/STREAM: 1..31 */
        uint8_t interrupt_enable;     /* Only DATA_READY/WATERMARK/OVERRUN are supported. */
        uint8_t interrupt_map;        /* Same bits: 0 routes to INT1, 1 to INT2. */
        uint8_t interrupt_active_low; /* 0=active high (default), 1=active low */
        uint8_t self_test;            /* 0=off, 1=on; requires ODR >=100 Hz. */
        int8_t offset_x;              /* Hardware offset codes, nominal 15.6 mg/LSB. */
        int8_t offset_y;
        int8_t offset_z;
    } ADXL345_Config_t;

    typedef struct
    {
        int16_t x;
        int16_t y;
        int16_t z;
    } ADXL345_RawData_t;

    typedef struct
    {
        ADXL345_RawData_t raw;
        float x_g;
        float y_g;
        float z_g;
        float x_ms2;
        float y_ms2;
        float z_ms2;
    } ADXL345_Data_t;

    typedef struct
    {
        uint8_t interrupt_source;
        uint8_t fifo_samples; /* 0..32; always 0 in bypass mode. */
    } ADXL345_DeviceStatus_t;

    typedef struct
    {
        ADXL345_Bus_t bus;
        ADXL345_Config_t config;
        uint8_t i2c_address;
        uint8_t chip_id;
        uint8_t initialized;
    } ADXL345_Handle_t;

    /** Defaults: +/-2g, 100 Hz, full resolution, STREAM FIFO, watermark 16,
     * measurement on, interrupts/self-test/offsets off. */
    ADXL345_Status_t ADXL345_GetDefaultConfig(ADXL345_Config_t *config);

    /** Verify DEVID and apply defaults. Bus ceiling must allow default 100 Hz.
     * Valid arguments reset the handle; argument errors leave it untouched.
     * On a started initialization failure, initialized is zero; retry Init().
     * ADXL345 has no software reset. Configuration explicitly sets owned registers.
     * No wait for first sample: reads may return NOT_READY until data arrives. */
    ADXL345_Status_t ADXL345_Init(ADXL345_Handle_t *handle, const ADXL345_Bus_t *bus,
                                  uint8_t i2c_address);

    /** Validate before I/O; enter standby, disable IRQs, discard old FIFO/data,
     * apply settings, read back owned registers, then commit software configuration.
     * Every successful reconfiguration flushes FIFO and restarts acquisition.
     * Any transfer/verification failure invalidates handle; recover with Init().
     * Sensor may be partially configured on failure; physical IRQ pins are not
     * guaranteed inactive until recovery. Invalid parameters leave state unchanged.
     * Self-test needs >=4 output periods settling; application manages averaging
     * and voltage-dependent pass limits. Init/Configure do not run a self-test. */
    ADXL345_Status_t ADXL345_Configure(ADXL345_Handle_t *handle, const ADXL345_Config_t *config);

    /** Read one complete XYZ sample in a single six-byte burst.
     * FIFO/STREAM returns oldest buffered sample, never claims it is the latest.
     * NOT_READY if no sample; STANDBY if measurement disabled. No sample-wait loop.
     * FIFO overflow can discard samples; drain fast enough or monitor status.
     * BYPASS checks DATA_READY; for guaranteed asynchronous XYZ consistency use
     * STREAM (default) or synchronize reads to the physical DATA_READY edge.
     * A failed data transfer may consume a hardware sample; no rollback is possible.
     * On every error, caller's output is unchanged. */
    ADXL345_Status_t ADXL345_ReadRaw(ADXL345_Handle_t *handle, ADXL345_RawData_t *raw);

    /** Read one sample and convert to g and m/s^2 using nominal 256 LSB/g at
     * full resolution, or range-dependent fixed 10-bit scale. Includes gravity;
     * no automatic zero-offset calibration or orientation compensation. */
    ADXL345_Status_t ADXL345_ReadData(ADXL345_Handle_t *handle, ADXL345_Data_t *data);

    /** Pure conversion, no I/O. Requires initialized handle; also valid in standby.
     * raw must have been captured with this handle's CURRENT range/resolution.
     * Hardware offsets are already applied by the sensor; not added again here. */
    ADXL345_Status_t ADXL345_ConvertRaw(const ADXL345_Handle_t *handle,
                                        const ADXL345_RawData_t *raw, ADXL345_Data_t *data);

    /** Snapshot source and FIFO depth (two transactions, not atomic).
     * Reading INT_SOURCE clears latched tap/activity/free-fall sources, even though
     * this driver doesn't configure those events. DATA_READY/WATERMARK/OVERRUN
     * are cleared by data reads. Output unchanged if either transaction fails. */
    ADXL345_Status_t ADXL345_ReadStatus(ADXL345_Handle_t *handle, ADXL345_DeviceStatus_t *status);

#ifdef __cplusplus
}
#endif
#endif /* ADXL345_H */
