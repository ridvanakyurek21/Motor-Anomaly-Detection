#ifndef APP_BOARD_H
#define APP_BOARD_H
#include "app_core.h"
#include "stm32f4xx_hal.h"
/* Confirm physical wiring and safety policy before setting to 1. */
#ifndef APP_MOTOR_COMMISSIONED
#define APP_MOTOR_COMMISSIONED 1
#endif
#define APP_PWM_RIGHT_CHANNEL TIM_CHANNEL_1
#define APP_PWM_LEFT_CHANNEL TIM_CHANNEL_2
#define APP_EN_PORT GPIOB
#define APP_EN_PINS (GPIO_PIN_0 | GPIO_PIN_1)
#define APP_BME_ADDRESS 0x76U
#define APP_ADXL_ADDRESS 0x53U
#define APP_INA_ADDRESS 0x40U
#define APP_NTC_BETA 3950.0f
#define APP_ENCODER_COUNTS 3960U
void AppStart(UART_HandleTypeDef *, I2C_HandleTypeDef *, I2C_HandleTypeDef *, TIM_HandleTypeDef *);
void AppPanic(void);
void AppBoardInit(I2C_HandleTypeDef *, I2C_HandleTypeDef *, TIM_HandleTypeDef *);
uint32_t AppBoardBoot(void);
int AppBoardMotor(void *, unsigned, int32_t);
void AppBoardFastInit(void);
void AppBoardEncoderService(void);
void AppBoardBusService(void); /* I2C bus recovery; call under the bus mutex */
bool AppBoardMotorReady(void);
int AppBoardConfigure(const AppConfig *);
void AppBoardDiagnostics(uint32_t, uint32_t *);
uint32_t AppBoardSensorReadyMask(void);
void AppBoardObserve(const AppSample *);
void AppBoardSlowInit(void);
/* At most one sample per call. 0=no due sample, 1=sample (including failures). */
int AppBoardFastRead(uint32_t, uint64_t, AppSample *);
int AppBoardSlowRead(uint32_t, uint64_t, AppSample *);
#endif
