#include "app_board.h"
#include "../../Components/ADXL345/adxl345_stm32.h"
#include "../../Components/INA226/ina226_stm32.h"
#include "../../Components/BME280/bme280_stm32.h"
#include "../../Components/NTC/ntc_stm32.h"
#include "../../Components/Motor_Encoder/motor_encoder_stm32.h"
#include "../../Components/BTS7960_Motor_Driver/bts7960_motor_driver_stm32.h"
#include <math.h>
#include <limits.h>
#include "app_debug.h"
extern ADC_HandleTypeDef hadc1;
extern TIM_HandleTypeDef htim3;
static I2C_HandleTypeDef *fast_bus, *slow_bus;
static BTS7960_STM32_Handle_t motor;
static ADXL345_Handle_t adxl;
static INA226_Handle_t ina;
static BME280_Handle_t bme;
static NTC_STM32_Handle_t ntc;

static ME_STM32_Handle encoder;
static ME_Data encoder_latest;
static int encoder_status = ME_NOT_READY;
static uint32_t encoder_service_ms;
static uint32_t encoder_resync_count, encoder_resync_log_ms;
/* Reported position = driver position + offset; the driver restarts from zero
 * after a resync, the offset keeps the published position continuous. */
static int64_t encoder_offset;
static int init_status[6];
static uint32_t sequence[6], due[6], retry[6];
static bool motor_ready;
static uint8_t bme_address = APP_BME_ADDRESS, adxl_address = APP_ADXL_ADDRESS;
static AppConfig settings = {
    {31, 100, 10, 5, 1, 20, APP_ENCODER_COUNTS, 3950, 10000, 10000, 100000, 800}};
static uint32_t adxl_decimation;
static bool ina_dirty;
static uint32_t sensor_count[6], sensor_errors[6], sensor_last_ms[6];
static int32_t sensor_status[6];

static bool enabled(unsigned sensor)
{
    return (settings.value[0] & (1U << (sensor - 1U))) != 0U;
}

static void ina_config(INA226_Config_t *c)
{
    INA226_GetDefaultConfig(c);
    c->shunt_ohms = (double)settings.value[10] / 1000000.0;
    c->max_expected_current_a = (double)settings.value[11] / 1000.0;
}

void AppBoardObserve(const AppSample *s)
{
    unsigned id = s->sensor;
    if (id < 1U || id > 5U)
    {
        return;
    }
    if (sensor_count[id] != UINT32_MAX)
    {
        ++sensor_count[id];
    }
    if (s->status && sensor_errors[id] != UINT32_MAX)
    {
        ++sensor_errors[id];
    }
    sensor_status[id] = s->status;
    sensor_last_ms[id] = HAL_GetTick();
}

uint32_t AppBoardSensorReadyMask(void)
{
    uint32_t mask = 0;
    for (unsigned i = 1; i <= 5U; ++i)
    {
        if (sensor_count[i] && sensor_status[i] == 0)
        {
            mask |= 1U << (i - 1U);
        }
    }
    return mask;
}

void AppBoardDiagnostics(uint32_t id, uint32_t *words)
{
    words[0] = id;
    words[1] = sensor_count[id];
    words[2] = sensor_errors[id];
    words[3] = (uint32_t)sensor_status[id];
    words[4] = sensor_last_ms[id];
    words[5] = (uint32_t)init_status[id];
    words[6] = (uint32_t)enabled((unsigned)id);
    words[7] = (uint32_t)(sensor_count[id] != 0U);
}

int AppBoardConfigure(const AppConfig *c)
{
    if (!AppConfigValid(c))
    {
        return -1;
    }
    NTC_Config_t n;
    (void)NTC_GetDefaultConfig(&n);
    n.beta_k = (float)c->value[7];
    n.nominal_resistance_ohm = (float)c->value[8];
    n.series_resistance_ohm = (float)c->value[9];
    NTC_Handle_t check = {0};
    if (NTC_Init(&check, &n) != NTC_OK)
    {
        return -1;
    }
    INA226_Config_t next;
    INA226_GetDefaultConfig(&next);
    next.shunt_ohms = (double)c->value[10] / 1000000.0;
    next.max_expected_current_a = (double)c->value[11] / 1000.0;
    INA226_Scaling_t scale;
    if (INA226_ComputeScaling(&next, &scale) != INA226_OK)
    {
        return -1;
    }
    /* Discard an unfinished pre-configuration conversion on the next enable. */
    ina_dirty = true;
    settings = *c;
    ntc.sensor = check;
    adxl_decimation = 0;
    /* Position counts remain continuous; only reported RPM scale changes. */
    for (unsigned i = 1; i <= 5U; ++i)
    {
        due[i] = HAL_GetTick();
    }
    return 0;
}

static int32_t scaled(double v, double scale)
{
    double n = v * scale;
    if (!isfinite(n) || n > INT32_MAX || n < INT32_MIN)
    {
        return INT32_MIN;
    }
    return (int32_t)n;
}

void AppBoardInit(I2C_HandleTypeDef *f, I2C_HandleTypeDef *s, TIM_HandleTypeDef *pwm)
{
    fast_bus = f;
    slow_bus = s;
    if (HAL_I2C_IsDeviceReady(f, (uint16_t)(APP_BME_ADDRESS << 1U), 1, 10) != HAL_OK &&
        HAL_I2C_IsDeviceReady(f, 0x77U << 1U, 1, 10) == HAL_OK)
    {
        bme_address = 0x77U;
    }
#ifndef VIRTUAL_ADXL
    if (HAL_I2C_IsDeviceReady(f, (uint16_t)(APP_ADXL_ADDRESS << 1U), 1, 10) != HAL_OK &&
        HAL_I2C_IsDeviceReady(f, 0x1dU << 1U, 1, 10) == HAL_OK)
    {
        adxl_address = 0x1dU;
    }
#endif
    AppLog("I2C", "I2C1 PB6/PB9 100kHz ADXL=0x%02x BME=0x%02x INA=0x%02x", adxl_address,
           bme_address, APP_INA_ADDRESS);
    __HAL_RCC_GPIOB_CLK_ENABLE();
    HAL_GPIO_WritePin(APP_EN_PORT, APP_EN_PINS, GPIO_PIN_RESET);
    GPIO_InitTypeDef gpio = {0};
    gpio.Pin = APP_EN_PINS;
    gpio.Mode = GPIO_MODE_OUTPUT_PP;
    gpio.Pull = GPIO_PULLDOWN;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(APP_EN_PORT, &gpio);
    if (APP_MOTOR_COMMISSIONED)
    {
        BTS7960_Config_t c;
        BTS7960_GetDefaultConfig(&c);
        c.command_timeout_ms = 0; /* AppControl owns 500ms heartbeat watchdog. */
        BTS7960_STM32_Hardware_t hw = {pwm,
                                       APP_PWM_RIGHT_CHANNEL,
                                       APP_PWM_LEFT_CHANNEL,
                                       APP_EN_PORT,
                                       APP_EN_PORT,
                                       GPIO_PIN_0,
                                       GPIO_PIN_1,
                                       0};
        uint32_t clock = HAL_RCC_GetPCLK2Freq();
        if ((RCC->CFGR & RCC_CFGR_PPRE2) != 0U)
        {
            clock *= 2U;
        }
        hw.timer_clock_hz = clock;
        int rc = (int)BTS7960_STM32_Init(&motor, &hw, &c);
        motor_ready = rc == BTS7960_OK;
        AppLog("MOTOR", "TIM1 20kHz EN=PB0/PB1 init=%d ready=%u", rc, (unsigned)motor_ready);
    }
}

bool AppBoardMotorReady(void)
{
    return motor_ready;
}

uint32_t AppBoardBoot(void)
{
    __HAL_RCC_RNG_CLK_ENABLE();
    RNG->CR = RNG_CR_RNGEN;
    uint32_t start = HAL_GetTick();
    while ((RNG->SR & RNG_SR_DRDY) == 0U)
    {
        if ((RNG->SR & (RNG_SR_CECS | RNG_SR_SECS)) || (uint32_t)(HAL_GetTick() - start) > 100U)
        {
            AppPanic();
        }
    }
    uint32_t value = RNG->DR;
    RNG->CR = 0;
    if (!value || value == 0xa5a5a5a5U)
    {
        AppPanic();
    }
    return value;
}

int AppBoardMotor(void *context, unsigned op, int32_t value)
{
    (void)context;
    if (!motor_ready)
    {
        return -1;
    }
    BTS7960_Status_t r = BTS7960_ERROR_PARAM;
    switch (op)
    {
    case APP_MOTOR_ARM:
        r = BTS7960_Arm(&motor.motor);
        break;
    case APP_MOTOR_DUTY:
        r = BTS7960_SetDuty(&motor.motor, value);
        break;
    case APP_MOTOR_STOP:
        r = BTS7960_Coast(&motor.motor);
        break;
    case APP_MOTOR_DISARM:
        r = BTS7960_Disarm(&motor.motor);
        break;
    case APP_MOTOR_FAULT:
        r = BTS7960_FaultStop(&motor.motor);
        break;
    case APP_MOTOR_CLEAR:
        r = BTS7960_ClearFault(&motor.motor);
        break;
    case APP_MOTOR_SERVICE:
        r = BTS7960_Service(&motor.motor);
        if (r == BTS7960_OK)
        {
            /* timer upset (e.g. lost MOE/CCER) is noticed here, not only at the next motor command */
            r = BTS7960_STM32_Check(&motor);
        }
        break;
    default:
        break;
    }
    if (op == APP_MOTOR_FAULT && r == BTS7960_ERROR_FAULT)
    {
        return 0;
    }
    if (op != APP_MOTOR_SERVICE)
    {
        AppLog("MOTOR", "op=%u value=%ld rc=%d", op, (long)value, (int)r);
    }
    return r == BTS7960_OK ? 0 : (r == BTS7960_WAIT_REVERSAL ? 1 : -1);
}

void AppBoardFastInit(void)
{
#ifdef VIRTUAL_ADXL
    AppLog("INIT", "ADXL345 VIRTUAL UART");
#else
    init_status[APP_SENSOR_ADXL] = (int)ADXL345_STM32_Init(&adxl, fast_bus, adxl_address);
#endif
    ME_Config c = {65535, APP_ENCODER_COUNTS, 20000, 500, 0};
    init_status[APP_SENSOR_ENCODER] = (int)ME_STM32_Start(&encoder, &htim3, &c);
    AppLog("INIT", "ADXL345 addr=0x%02x rc=%d; encoder PC6/PB5 rc=%d counts/rev=%u", adxl_address,
           init_status[APP_SENSOR_ADXL], init_status[APP_SENSOR_ENCODER], APP_ENCODER_COUNTS);
}

/* I2C bus recovery (STM32F4 errata 2.14.7 / I2C-bus spec 3.1.16).  A transfer aborted by noise or a slave
 * reset mid-byte can leave a slave holding SDA low, or the peripheral's BUSY flag stuck; every later transfer then
 * times out and the bus stays dead until an MCU reset.  Called under the bus mutex, so no transfer is in progress:
 * BUSY seen on 3 consecutive 1 ms calls means a stuck bus.  Then: peripheral off, up to 9 SCL clocks by GPIO
 * until the slave releases SDA, a STOP, peripheral re-initialised (HAL_I2C_Init also pulses SWRST).  At most once
 * per second; the sensors' own 5 s re-init paths bring them back afterwards. */
#define BUS_SCL GPIO_PIN_6
#define BUS_SDA GPIO_PIN_9
static uint32_t bus_busy_count, bus_recover_ms, bus_recoveries;

static void bus_delay(void)
{
    for (volatile uint32_t i = 0; i < 150U; ++i) /* ~5 us at 168 MHz: <= 100 kHz clocks */
    {
    }
}

static void bus_recover(I2C_HandleTypeDef *h)
{
    (void)HAL_I2C_DeInit(h); /* MspDeInit: pins back to input, I2C1 clock off */
    HAL_GPIO_WritePin(GPIOB, BUS_SCL | BUS_SDA, GPIO_PIN_SET);
    GPIO_InitTypeDef g = {0};
    g.Pin = BUS_SCL | BUS_SDA;
    g.Mode = GPIO_MODE_OUTPUT_OD;
    g.Pull = GPIO_PULLUP;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOB, &g);
    bus_delay();
    unsigned clocks = 0U;
    while (clocks < 9U && HAL_GPIO_ReadPin(GPIOB, BUS_SDA) == GPIO_PIN_RESET)
    {
        HAL_GPIO_WritePin(GPIOB, BUS_SCL, GPIO_PIN_RESET);
        bus_delay();
        HAL_GPIO_WritePin(GPIOB, BUS_SCL, GPIO_PIN_SET);
        bus_delay();
        ++clocks;
    }
    /* STOP: SDA low -> high while SCL is high */
    HAL_GPIO_WritePin(GPIOB, BUS_SCL, GPIO_PIN_RESET);
    bus_delay();
    HAL_GPIO_WritePin(GPIOB, BUS_SDA, GPIO_PIN_RESET);
    bus_delay();
    HAL_GPIO_WritePin(GPIOB, BUS_SCL, GPIO_PIN_SET);
    bus_delay();
    HAL_GPIO_WritePin(GPIOB, BUS_SDA, GPIO_PIN_SET);
    bus_delay();
    int sda = HAL_GPIO_ReadPin(GPIOB, BUS_SDA) == GPIO_PIN_SET;
    HAL_GPIO_DeInit(GPIOB, BUS_SCL | BUS_SDA);
    HAL_StatusTypeDef rc = HAL_I2C_Init(h); /* MspInit: AF open drain again */
    ++bus_recoveries;
    /* sensors that failed meanwhile re-initialise at their next call, not 5 s later (the PC declares an I2C lock
     * after 3 s without data) */
    uint32_t now = HAL_GetTick();
    retry[APP_SENSOR_ADXL] = now - 5000U;
    retry[APP_SENSOR_INA] = now - 5000U;
    retry[APP_SENSOR_BME] = now - 5000U;
    AppLog("I2C", "bus recovery n=%lu clocks=%u sda=%d init=%d busy=%d", (unsigned long)bus_recoveries,
           clocks, sda, (int)rc, (int)(__HAL_I2C_GET_FLAG(h, I2C_FLAG_BUSY) != RESET));
}

void AppBoardBusService(void)
{
    I2C_HandleTypeDef *h = fast_bus;
    if (!h || h->State != HAL_I2C_STATE_READY)
    {
        bus_busy_count = 0U;
        return;
    }
    /* a STOP just generated by the previous transfer clears BUSY a few us later: give it ~100 us */
    for (unsigned i = 0U; i < 20U && __HAL_I2C_GET_FLAG(h, I2C_FLAG_BUSY) != RESET; ++i)
    {
        bus_delay();
    }
    if (__HAL_I2C_GET_FLAG(h, I2C_FLAG_BUSY) == RESET)
    {
        bus_busy_count = 0U;
        return;
    }
    uint32_t now = HAL_GetTick();
    if (++bus_busy_count < 3U || (bus_recoveries && (uint32_t)(now - bus_recover_ms) < 1000U))
    {
        return;
    }
    bus_busy_count = 0U;
    bus_recover_ms = now;
    bus_recover(h); /* fast_bus == slow_bus == I2C1 on PB6/PB9 (main.c) */
}

void AppBoardEncoderService(void)
{
    uint32_t now = HAL_GetTick();
    if ((uint32_t)(now - encoder_service_ms) < 20U || init_status[APP_SENSOR_ENCODER])
    {
        return;
    }
    encoder_service_ms = now;
    ME_Data next;
    int rc = (int)ME_STM32_Read(&encoder, &next);
    if (rc == ME_OK)
    {
        encoder_latest = next;
        encoder_status = ME_OK;
    }
    else if (rc == ME_TRACKING_LOST || rc == ME_OVERFLOW)
    {
        /* The tracker latches "lost" after one implausible step (noise burst,
         * connector pulled while turning) or a >max_gap read pause, and the
         * driver never clears it: the encoder then stayed silent until reset.
         * Resynchronise to the current counter (driver restarts at zero) and
         * carry the last good position in encoder_offset, so speed resumes
         * within one service period and the published position does not jump.
         * Counts during the lost interval are not recoverable.  The sample
         * taken now reports the event once (status TRACKING_LOST). */
        if (ME_STM32_Rebase(&encoder) == ME_OK)
        {
            encoder_offset += encoder_latest.position_counts;
            encoder_latest.position_counts = 0;
            encoder_latest.rpm = 0.0;
            ++encoder_resync_count;
            if ((uint32_t)(now - encoder_resync_log_ms) >= 1000U)
            {
                encoder_resync_log_ms = now;
                AppLog("ENC", "tracking lost (rc=%d) -> resync #%lu", rc,
                       (unsigned long)encoder_resync_count);
            }
        }
        encoder_status = rc;
    }
    else if (rc != ME_NO_TIME)
    {
        encoder_status = rc;
    }
}

void AppBoardSlowInit(void)
{
    INA226_Config_t c;
    ina_config(&c);
    init_status[APP_SENSOR_INA] = (int)INA226_STM32_Init(&ina, slow_bus, APP_INA_ADDRESS, &c);
    init_status[APP_SENSOR_BME] = (int)BME280_STM32_Init(&bme, slow_bus, bme_address);
    NTC_Config_t n;
    (void)NTC_GetDefaultConfig(&n);
    n.beta_k = APP_NTC_BETA;
    init_status[APP_SENSOR_NTC] = (int)NTC_STM32_Init(&ntc, &hadc1, &n, 4);
    AppLog("INIT", "INA226 addr=0x%02x rc=%d; BME280 addr=0x%02x rc=%d; NTC PA0 rc=%d",
           APP_INA_ADDRESS, init_status[APP_SENSOR_INA], bme_address, init_status[APP_SENSOR_BME],
           init_status[APP_SENSOR_NTC]);
}

static void begin_sample(AppSample *s, unsigned sensor, uint64_t us)
{
    *s = (AppSample){0};
    s->sensor = (uint8_t)sensor;
    s->timestamp_us = us;
    s->sequence = ++sequence[sensor];
    s->flags = APP_FLAG_TIME_ESTIMATED;
    s->status = init_status[sensor];
}

static bool elapsed(uint32_t now, uint32_t *last, uint32_t period)
{
    if ((uint32_t)(now - *last) < period)
    {
        return false;
    }
    *last = now;
    return true;
}

int AppBoardFastRead(uint32_t now, uint64_t us, AppSample *s)
{
    /* Encoder first, then drain at most one FIFO sample per 1ms call. */
    if (enabled(APP_SENSOR_ENCODER) &&
        elapsed(now, &due[APP_SENSOR_ENCODER], 1000U / settings.value[5]))
    {
        begin_sample(s, APP_SENSOR_ENCODER, us);
        ME_Data d = encoder_latest;
        s->flags |= APP_FLAG_UNCALIBRATED;
        if (!s->status)
        {
            s->status = encoder_status;
            if (!s->status)
            {
                s->value[0] =
                    scaled(d.rpm * (double)APP_ENCODER_COUNTS / (double)settings.value[6], 1000);
                int64_t position = d.position_counts + encoder_offset;
                s->value[1] = (int32_t)(uint32_t)position;
                s->value[2] = (int32_t)(uint32_t)((uint64_t)position >> 32);
            }
        }
        return 1;
    }
    if (init_status[APP_SENSOR_ADXL])
    {
        if (!enabled(APP_SENSOR_ADXL))
        {
            return 0;
        }
        if (!elapsed(now, &due[APP_SENSOR_ADXL], 1000))
        {
            return 0;
        }
        if ((uint32_t)(now - retry[APP_SENSOR_ADXL]) >= 5000U)
        {
            retry[APP_SENSOR_ADXL] = now;
            init_status[APP_SENSOR_ADXL] = (int)ADXL345_STM32_Init(&adxl, fast_bus, adxl_address);
        }
        begin_sample(s, APP_SENSOR_ADXL, us);
        s->flags |= APP_FLAG_GAP;
        /* Successful reinit has no measurement yet; never emit zero as real data. */
        if (!s->status)
        {
            s->status = ADXL345_ERROR_NOT_READY;
        }
        return 1;
    }
    ADXL345_DeviceStatus_t status;
    int rc = (int)ADXL345_ReadStatus(&adxl, &status);
    if (rc == 0 && status.fifo_samples == 0)
    {
        return 0;
    }
    ADXL345_RawData_t d = {0};
    uint64_t stamp = us;
    uint8_t flags = 0;
    if (!rc)
    {
        uint64_t age = (uint64_t)(status.fifo_samples - 1U) * 10000U;
        if (us >= age)
        {
            stamp = us - age;
        }
        if (status.interrupt_source & ADXL345_INT_OVERRUN)
        {
            flags = APP_FLAG_GAP;
        }
        rc = (int)ADXL345_ReadRaw(&adxl, &d);
    }
    if (!enabled(APP_SENSOR_ADXL))
    {
        return 0;
    }
    if (!rc && !flags && ++adxl_decimation < 100U / settings.value[1])
    {
        return 0;
    }
    adxl_decimation = 0;
    begin_sample(s, APP_SENSOR_ADXL, stamp);
    s->status = rc;
    s->flags |= flags;
    if (!rc)
    {
        s->value[0] = d.x;
        s->value[1] = d.y;
        s->value[2] = d.z;
    }
    if (s->status && s->status != ADXL345_ERROR_NOT_READY)
    {
        init_status[APP_SENSOR_ADXL] = s->status;
        due[APP_SENSOR_ADXL] = now;
        retry[APP_SENSOR_ADXL] = now;
    }
    return 1;
}

int AppBoardSlowRead(uint32_t now, uint64_t us, AppSample *s)
{
    if (ina_dirty && enabled(APP_SENSOR_INA))
    {
        INA226_Config_t config;
        ina_config(&config);
        init_status[APP_SENSOR_INA] =
            (int)INA226_STM32_Init(&ina, slow_bus, APP_INA_ADDRESS, &config);
        retry[APP_SENSOR_INA] = now;
        ina_dirty = false;
    }
    if (enabled(APP_SENSOR_INA) && !init_status[APP_SENSOR_INA] && ina.pending)
    {
        INA226_Data_t d;
        int rc = (int)INA226_PollRead(&ina, &d);
        if (rc == INA226_ERROR_NOT_READY)
        {
            return 0;
        }
        begin_sample(s, APP_SENSOR_INA, us);
        s->status = rc;
        if (!rc)
        {
            s->value[0] = scaled(d.current_a, 1000000);
            s->value[1] = scaled(d.bus_voltage_v, 1000);
            s->value[2] = scaled(d.power_w, 1000);
            if (d.warnings)
            {
                s->flags |= APP_FLAG_UNCALIBRATED;
            }
        }
        else
        {
            (void)INA226_Cancel(&ina);
            if (!ina.initialized)
            {
                init_status[APP_SENSOR_INA] = rc;
                retry[APP_SENSOR_INA] = now;
            }
        }
        return 1;
    }
    if (enabled(APP_SENSOR_INA) && elapsed(now, &due[APP_SENSOR_INA], 1000U / settings.value[2]))
    {
        if (!init_status[APP_SENSOR_INA])
        {
            int rc = (int)INA226_StartConversion(&ina);
            if (!rc)
            {
                return 0;
            }
            begin_sample(s, APP_SENSOR_INA, us);
            s->status = rc;
            if (!ina.initialized)
            {
                init_status[APP_SENSOR_INA] = rc;
                retry[APP_SENSOR_INA] = now;
            }
            return 1;
        }
        if ((uint32_t)(now - retry[APP_SENSOR_INA]) >= 5000U)
        {
            retry[APP_SENSOR_INA] = now;
            INA226_Config_t config;
            ina_config(&config);
            init_status[APP_SENSOR_INA] =
                (int)INA226_STM32_Init(&ina, slow_bus, APP_INA_ADDRESS, &config);
        }
        begin_sample(s, APP_SENSOR_INA, us);
        if (!s->status)
        {
            s->status = INA226_ERROR_NOT_READY;
        }
        return 1;
    }
    if (enabled(APP_SENSOR_NTC) && elapsed(now, &due[APP_SENSOR_NTC], 1000U / settings.value[3]))
    {
        begin_sample(s, APP_SENSOR_NTC, us);
        s->flags |= APP_FLAG_UNCALIBRATED;
        NTC_STM32_Data_t d;
        if (!s->status)
        {
            s->status = (int32_t)NTC_STM32_ReadData(&ntc, &d);
            if (!s->status)
            {
                s->value[0] = scaled(d.measurement.temperature_c, 1000);
                s->value[1] = (int32_t)d.measurement.adc_code;
                s->value[2] = scaled(d.measurement.resistance_ohm, 1);
            }
        }
        return 1;
    }
    if (enabled(APP_SENSOR_BME) && elapsed(now, &due[APP_SENSOR_BME], 1000))
    {
        if (init_status[APP_SENSOR_BME] && (uint32_t)(now - retry[APP_SENSOR_BME]) >= 5000U)
        {
            retry[APP_SENSOR_BME] = now;
            init_status[APP_SENSOR_BME] = (int)BME280_STM32_Init(&bme, slow_bus, bme_address);
        }
        begin_sample(s, APP_SENSOR_BME, us);
        BME280_Data_t d;
        if (!s->status)
        {
            s->status = (int32_t)BME280_ReadData(&bme, &d);
            if (!s->status)
            {
                s->value[0] = scaled(d.temperature_c, 1000);
                s->value[1] = scaled(d.pressure_pa, 1);
                s->value[2] = scaled(d.humidity_percent, 1000);
            }
            else if (s->status != BME280_ERROR_NOT_READY)
            {
                init_status[APP_SENSOR_BME] = s->status;
                retry[APP_SENSOR_BME] = now;
            }
        }
        return 1;
    }
    return 0;
}
