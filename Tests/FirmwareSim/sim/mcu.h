/* STM32F407 peripheral models of the firmware simulator. */
#ifndef FWSIM_MCU_H
#define FWSIM_MCU_H
#include <stdbool.h>
#include <stdint.h>

/* Peripheral registers live in shared memory mapped twice: at the real STM32 address for the firmware (pages with
 * read/write side effects are protected and every access traps, see mcu.c) and at an alias for the models. */
void *mcu_alias(uintptr_t cpu_addr);
#define AREG(lvalue) (*(volatile uint32_t *)mcu_alias((uintptr_t) & (lvalue)))

void mcu_lock(void);
void mcu_unlock(void);
uint32_t mcu_hclk(void);
uint32_t mcu_pclk1(void);
uint32_t mcu_pclk2(void);
void mcu_report(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

/* devices.c ---------------------------------------------------------------------------------------- */
void dev_init(void);
void dev_tick(uint64_t now_ns);
/* I2C bus (I2C1).  Address phase: 0 = ACK, 1 = NACK, 2 = slave stretches SCL forever. */
int dev_i2c_address(uint8_t addr7, bool read);
void dev_i2c_write(uint8_t addr7, const uint8_t *data, uint16_t n);
void dev_i2c_read(uint8_t addr7, uint8_t *data, uint16_t n);
bool dev_i2c_sda_stuck(void);
void dev_i2c_scl_pulse(void); /* SCL driven as GPIO (bus recovery clocks) */
bool sim_i2c_busy(void);       /* hal_sim: I2C1 SR2.BUSY */
void sim_i2c_swrst(void);      /* hal_sim: I2C1 CR1.SWRST written */
uint16_t dev_adc(unsigned channel);
void dev_motor(int32_t duty_units, bool enabled, bool brake, uint64_t now_ns);
double dev_encoder_delta(uint64_t now_ns);
bool dev_control(const char *line); /* false: not a device command */
#endif
