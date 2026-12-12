#!/usr/bin/env bash
# Build the firmware simulator: the UNMODIFIED firmware (Core/Src main + MSP + IRQ handlers, App/Src, Components)
# + the real FreeRTOS kernel + the real ST HAL drivers, compiled for the x86-64 host on top of the simulated
# STM32F407 (Tests/FirmwareSim/sim).  Output: $OUT/fwsim (default App/Data/fwsim/build, not committed).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SIM="$ROOT/Tests/FirmwareSim"
OUT="${FWSIM_BUILD:-$ROOT/App/Data/fwsim/build}"
CC="${CC:-gcc}"
mkdir -p "$OUT/obj"

INC=(
  -I"$SIM/include" -I"$SIM/sim"
  -I"$ROOT/Core/Inc" -I"$ROOT/App/Inc"
  -I"$ROOT/Drivers/STM32F4xx_HAL_Driver/Inc" -I"$ROOT/Drivers/STM32F4xx_HAL_Driver/Inc/Legacy"
  -I"$ROOT/Drivers/CMSIS/Device/ST/STM32F4xx/Include" -I"$ROOT/Drivers/CMSIS/Include"
  -I"$ROOT/USB_HOST/App" -I"$ROOT/USB_HOST/Target"
  -I"$ROOT/Middlewares/ST/STM32_USB_Host_Library/Core/Inc"
  -I"$ROOT/Middlewares/ST/STM32_USB_Host_Library/Class/CDC/Inc"
  -I"$ROOT/Middlewares/Third_Party/FreeRTOS/Source/include"
)
CFLAGS=(-O1 -g -fno-pie -fno-omit-frame-pointer -pthread -DUSE_HAL_DRIVER -DSTM32F407xx -DDEBUG
        -Wall -Wextra -Wno-unused-parameter -Wno-int-to-pointer-cast -Wno-pointer-to-int-cast
        -Wno-missing-field-initializers -Wno-sign-compare -Wno-overflow)
HAL="$ROOT/Drivers/STM32F4xx_HAL_Driver/Src"
RTOS="$ROOT/Middlewares/Third_Party/FreeRTOS/Source"

# "<source>|<extra flags>"
UNITS=(
  "$ROOT/Core/Src/main.c|-Dmain=fw_main"
  "$ROOT/Core/Src/stm32f4xx_it.c|"
  "$ROOT/Core/Src/stm32f4xx_hal_msp.c|"
)
for f in "$ROOT"/App/Src/*.c "$ROOT"/Components/*/*.c; do UNITS+=("$f|"); done
for f in tasks queue list; do UNITS+=("$RTOS/$f.c|"); done
for m in hal hal_cortex hal_rcc hal_rcc_ex hal_gpio hal_dma hal_dma_ex hal_uart hal_tim hal_tim_ex hal_spi \
         hal_i2s hal_i2s_ex hal_pwr hal_pwr_ex hal_flash hal_flash_ex hal_exti hal_adc_ex; do
  UNITS+=("$HAL/stm32f4xx_$m.c|")
done
UNITS+=("$HAL/stm32f4xx_hal_i2c.c|-DHAL_I2C_Mem_Read=real_HAL_I2C_Mem_Read -DHAL_I2C_Mem_Write=real_HAL_I2C_Mem_Write -DHAL_I2C_IsDeviceReady=real_HAL_I2C_IsDeviceReady")
UNITS+=("$HAL/stm32f4xx_hal_adc.c|-DHAL_ADC_Start=real_HAL_ADC_Start -DHAL_ADC_PollForConversion=real_HAL_ADC_PollForConversion -DHAL_ADC_Stop=real_HAL_ADC_Stop")
for f in port mcu hal_sim devices; do UNITS+=("$SIM/sim/$f.c|"); done

compile() {
  local src="${1%%|*}" extra="${1#*|}"
  # what-if builds: FWSIM_OVERRIDE_DIR/<file>.c replaces the firmware file of the same name (proposed patches
  # are evaluated in a separate FWSIM_BUILD dir; the firmware sources themselves are never modified)
  if [[ -n "${FWSIM_OVERRIDE_DIR:-}" && -f "$FWSIM_OVERRIDE_DIR/$(basename "$src")" ]]; then
    src="$FWSIM_OVERRIDE_DIR/$(basename "$src")"; extra="$extra -I$(dirname "${1%%|*}")"
    echo "override: $src"
  fi
  local obj="$OUT/obj/$(basename "${src%.c}").o"
  # shellcheck disable=SC2086
  "$CC" "${CFLAGS[@]}" "${INC[@]}" $extra -c "$src" -o "$obj" 2> "$obj.log" || { cat "$obj.log"; return 1; }
  grep -q "warning" "$obj.log" && { echo "== $(basename "$src")"; grep -A3 "warning" "$obj.log" | head -40; } || true
  # UL_STM32 (uart_link_stm32.c memory_ok) requires the DMA-visible link objects of app_uart.c in SRAM
  if [[ "$(basename "$src")" == app_uart.c ]]; then
    objcopy --rename-section .bss=.sram_bss,alloc,data "$obj"
  fi
}
export -f compile
export OUT CC FWSIM_OVERRIDE_DIR
export CFLAGS_STR="${CFLAGS[*]}" INC_STR="${INC[*]}"
pids=()
fail=0
for u in "${UNITS[@]}"; do
  compile "$u" &
  pids+=($!)
  if (( ${#pids[@]} >= 16 )); then wait "${pids[0]}" || fail=1; pids=("${pids[@]:1}"); fi
done
for p in "${pids[@]}"; do wait "$p" || fail=1; done
(( fail == 0 )) || { echo "compile failed"; exit 1; }

"$CC" -no-pie -rdynamic -pthread -o "$OUT/fwsim" "$OUT"/obj/*.o -lm \
  -Wl,--section-start=.sram_bss=0x20000000 -Wl,-z,noexecstack
echo "built $OUT/fwsim"
