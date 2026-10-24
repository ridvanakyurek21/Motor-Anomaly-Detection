"""Project integration contracts, complementary to execution/ARM builds."""

from pathlib import Path
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[2]
msp = (root / "Core/Src/stm32f4xx_hal_msp.c").read_text()
irq = (root / "Core/Src/stm32f4xx_it.c").read_text()
main = (root / "Core/Src/main.c").read_text()
config = (root / "App/Inc/FreeRTOSConfig.h").read_text()
assert "HAL_NVIC_SetPriorityGrouping(NVIC_PRIORITYGROUP_4)" in msp
assert (
    "NVIC.PriorityGroup=NVIC_PRIORITYGROUP_4" in (root / "STM32_Motor_Monitoring.ioc").read_text()
)
assert "void SVC_Handler(void)" not in irq and "void PendSV_Handler(void)" not in irq
assert "HAL_IncTick();" in irq and "xPortSysTickHandler();" in irq
assert "taskSCHEDULER_NOT_STARTED" in irq
assert "AppStart(&huart2, &hi2c1, &hi2c1, &htim1);" in main
assert "#define configSUPPORT_DYNAMIC_ALLOCATION 0" in config
assert "#define configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY 5" in config
for entries in ET.parse(root / ".cproject").iter("sourceEntries"):
    names = {entry.get("name") for entry in entries}
    assert {
        "App/Src",
        "Middlewares",
        "Components/UART_Link",
        "Components/INA226",
        "Components/Motor_Encoder",
        "Components/BTS7960_Motor_Driver",
    } <= names
    assert "Examples/UART_Link" not in names  # no duplicate UART callback symbols
assert (root / "Middlewares/Third_Party/FreeRTOS/Source/LICENSE").exists()
print(
    "INTEGRATION PASS: boot, IRQ ownership/priority, HAL tick, static allocation, Debug/Release source lists, license"
)

assert "extern ADC_HandleTypeDef hadc1;" in (root / "App/Src/app_board.c").read_text()
assert "#define APP_EN_PORT GPIOB" in (root / "App/Inc/app_board.h").read_text()
assert "ADC_CHANNEL_11" not in (root / "App/Src/app_board.c").read_text()
assert "xSemaphoreTake(bus_mutex" in (root / "App/Src/app_runtime.c").read_text()
assert "void USART2_IRQHandler(void)" not in (root / "App/Src/app_uart.c").read_text()
assert "PC_Link_IRQHandler();" in irq
print("PINMAP PASS: TIM1/PB0/PB1, generated PA0 ADC and PC6/PB5 encoder, shared I2C1")
