#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cc=${ARM_CC:-/opt/st/stm32cubeide_2.2.0/plugins/com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.14.3.rel1.linux64_1.0.100.202602081740/tools/bin/arm-none-eabi-gcc}
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
for file in Components/UART_Link/uart_link.c Components/UART_Link/uart_protocol.c \
 Components/UART_Link/uart_link_stm32.c App/Src/app_uart.c; do
 "$cc" -std=c11 -O2 -Wall -Wextra -Werror -Wconversion -Wshadow \
 -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard \
 -DUSE_HAL_DRIVER -DSTM32F407xx -I"$root/Core/Inc" -I"$root/App/Inc" \
 -isystem "$root/Drivers/STM32F4xx_HAL_Driver/Inc" \
 -isystem "$root/Drivers/CMSIS/Device/ST/STM32F4xx/Include" \
 -isystem "$root/Drivers/CMSIS/Include" -c "$root/$file" \
 -o "$build/$(basename "$file").o"
done
printf '%s\n' 'ARM real HAL: core, protocol, STM32 adapter and active USART2 DMA binding compiled with strict warnings'
