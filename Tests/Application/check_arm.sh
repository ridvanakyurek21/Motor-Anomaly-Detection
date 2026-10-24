#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cc=${ARM_CC:-/opt/st/stm32cubeide_2.2.0/plugins/com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.14.3.rel1.linux64_1.0.100.202602081740/tools/bin/arm-none-eabi-gcc}
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
for commissioned in 0 1; do
for file in App/Src/app_core.c App/Src/app_runtime.c App/Src/app_board.c App/Src/app_uart.c App/Src/app_debug.c; do
 "$cc" -std=c11 -O2 -Wall -Wextra -Werror -Wconversion -Wshadow \
 -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard \
 -DUSE_HAL_DRIVER -DSTM32F407xx -DAPP_MOTOR_COMMISSIONED="$commissioned" -I"$root/App/Inc" \
 -isystem "$root/Middlewares/Third_Party/FreeRTOS/Source/include" \
 -isystem "$root/Middlewares/Third_Party/FreeRTOS/Source/portable/GCC/ARM_CM4F" -I"$root/Core/Inc" \
 -isystem "$root/Drivers/STM32F4xx_HAL_Driver/Inc" \
 -isystem "$root/Drivers/CMSIS/Device/ST/STM32F4xx/Include" \
 -isystem "$root/Drivers/CMSIS/Include" -c "$root/$file" \
 -o "$build/$(basename "$file").o"
done
done
printf '%s\n' 'ARM application: strict build against real HAL, CMSIS and FreeRTOS'
