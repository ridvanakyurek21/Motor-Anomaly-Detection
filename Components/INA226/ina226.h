/** Portable INA226 I2C driver. Coherent triggered shunt+bus acquisitions.
 * Exclusive register ownership; serialize device/shared-bus access externally.
 * No allocation, globals, printf or HAL dependency. Main/task context only.
 */
#ifndef INA226_H
#define INA226_H
#include <stdint.h>
#ifdef __cplusplus
extern "C"
{
#endif
#define INA226_I2C_ADDR_DEFAULT 0x40U
#define INA226_WARNING_SHUNT_RAIL 1U
#define INA226_WARNING_CURRENT_RAIL 2U
#define INA226_WARNING_BUS_RANGE 4U
#define INA226_WARNING_EXPECTED_CURRENT 8U
#define INA226_FLAG_ALERT 0x0010U
#define INA226_FLAG_READY 0x0008U
#define INA226_FLAG_OVERFLOW 0x0004U

    typedef enum
    {
        INA226_OK = 0,
        INA226_ERROR_NULL = -1,
        INA226_ERROR_PARAM = -2,
        INA226_ERROR_NOT_INITIALIZED = -3,
        INA226_ERROR_ID = -4,
        INA226_ERROR_I2C = -5,
        INA226_ERROR_TIMEOUT = -6,
        INA226_ERROR_BUSY = -7,
        INA226_ERROR_VERIFY = -8,
        INA226_ERROR_NOT_READY = -9,
        INA226_ERROR_OVERFLOW = -10
    } INA226_Status_t;

    /* Hardware encodings for averaging and conversion-time settings. */
    typedef enum
    {
        INA226_AVG_1 = 0,
        INA226_AVG_4,
        INA226_AVG_16,
        INA226_AVG_64,
        INA226_AVG_128,
        INA226_AVG_256,
        INA226_AVG_512,
        INA226_AVG_1024
    } INA226_Average_t;

    typedef enum
    {
        INA226_CT_140US = 0,
        INA226_CT_204US,
        INA226_CT_332US,
        INA226_CT_588US,
        INA226_CT_1100US,
        INA226_CT_2116US,
        INA226_CT_4156US,
        INA226_CT_8244US
    } INA226_ConversionTime_t;

    typedef enum
    {
        INA226_ALERT_NONE = 0,
        INA226_ALERT_SHUNT_OVER,
        INA226_ALERT_SHUNT_UNDER,
        INA226_ALERT_BUS_OVER,
        INA226_ALERT_BUS_UNDER,
        INA226_ALERT_POWER_OVER
    } INA226_Alert_t;

    typedef struct
    {
        double shunt_ohms;             /* Actual resistor: R100=0.1, R010=0.01 */
        double max_expected_current_a; /* magnitude, within physical shunt range */
        INA226_Average_t averaging;
        INA226_ConversionTime_t bus_time, shunt_time;
        INA226_Alert_t alert;
        double alert_limit; /* volts for SHUNT/BUS, watts for POWER; ignored for NONE */
        uint8_t alert_active_high, alert_latched, alert_conversion_ready;
    } INA226_Config_t;

    typedef struct
    {
        uint16_t calibration, config_register, mask_register, alert_limit_register;
        double current_lsb_a, power_lsb_w;
        uint32_t nominal_conversion_us, conversion_timeout_ms;
    } INA226_Scaling_t;

    typedef struct
    {
        uint16_t shunt, bus, current, power, mask;
    } INA226_Raw_t;

    typedef struct
    {
        INA226_Raw_t raw;
        double shunt_voltage_v, bus_voltage_v, current_a;
        double power_w;     /* unsigned hardware POWER register, not signed power */
        double signed_vi_w; /* Vavg * Iavg; NOT the average of instantaneous power */
        uint32_t warnings;
        uint8_t within_measurement_range; /* false on rail/bus-range warnings */
    } INA226_Data_t;

    typedef struct
    {
        void *context;
        INA226_Status_t (*read)(void *, uint8_t, uint8_t, uint8_t *, uint16_t, uint32_t);
        INA226_Status_t (*write)(void *, uint8_t, uint8_t, const uint8_t *, uint16_t, uint32_t);
        uint32_t (*get_tick)(void *); /* wrapping monotonic ms */
        void (*delay_ms)(void *, uint32_t);
    } INA226_Bus_t;

    typedef struct
    {
        INA226_Bus_t bus;
        INA226_Config_t config;
        INA226_Scaling_t scaling;
        uint32_t started_ms;
        uint16_t observed_flags;
        uint8_t address, initialized, pending, ready;
    } INA226_Handle_t;

/* Timeout passed to each bus transfer (not a whole-call deadline). */
#define INA226_TRANSFER_TIMEOUT_MS 100U
    void INA226_GetDefaultConfig(INA226_Config_t *config);
    /* Pure config/calibration/alert computation. Outputs unchanged on error. */
    INA226_Status_t INA226_ComputeScaling(const INA226_Config_t *, INA226_Scaling_t *);
    /* Pure decoding, explicit signed conversion. OVF is an error; output unchanged.
     * Rail/out-of-range raw values remain available with warnings for diagnostics. */
    INA226_Status_t INA226_Decode(const INA226_Config_t *, const INA226_Raw_t *, INA226_Data_t *);
    /* Zero-initialize handle. Valid Init/Configure attempts invalidate old state
     * before first IO. On IO/readback failure call Init again: no stale scaling and
     * no automatic rollback. Invalid arguments leave existing state untouched.
     * Init checks TI/die IDs; owns CONFIG/CALIBRATION/MASK/ALERT_LIMIT. No soft reset.
     * Configure selects shutdown; each measurement explicitly triggers both ADCs.
     */
    INA226_Status_t INA226_InitWithBus(INA226_Handle_t *, const INA226_Bus_t *, uint8_t,
                                       const INA226_Config_t *);
    INA226_Status_t INA226_Configure(INA226_Handle_t *, const INA226_Config_t *);
    INA226_Status_t INA226_StartConversion(INA226_Handle_t *);
    /* Nonblocking with respect to conversion wait, but bus transactions block.
     * Poll clears hardware CVRF/AFF as documented; flags are accumulated in handle.
     * Read failures retain ready latch for retry. Timeout/overflow abort acquisition.
     * Register mismatch invalidates handle. Output unchanged on any error.
     * External readers of MASK/ENABLE would consume flags: forbidden while owned.
     */
    INA226_Status_t INA226_PollRead(INA226_Handle_t *, INA226_Data_t *);
    /* Blocking convenience Start + Poll + Delay. BUSY if conversion already pending.
     * Conversion deadline computed from ADC/averaging settings plus timing margin.
     * Running tick/delay required. No ISR calls. */
    INA226_Status_t INA226_ReadData(INA226_Handle_t *, INA226_Data_t *);
    INA226_Status_t INA226_Cancel(INA226_Handle_t *);
    const char *INA226_StatusString(INA226_Status_t);
#ifdef __cplusplus
}
#endif
#endif
