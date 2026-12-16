#!/usr/bin/env python3
"""Reproducible ARM build independent of CubeIDE's generated makefiles."""

from pathlib import Path
import glob
import os
import subprocess
import concurrent.futures

root = Path(__file__).resolve().parents[1]
cc = os.environ.get("ARM_CC") or next(
    iter(glob.glob("/opt/st/stm32cubeide_*/plugins/*gnu-tools*/tools/bin/arm-none-eabi-gcc")),
    "arm-none-eabi-gcc",
)
out = root / "Firmware"
virtual = os.environ.get("VIRTUAL_ADXL") == "1"
if virtual:
    out = out / "virtual-adxl"
out.mkdir(parents=True, exist_ok=True)
rtos = root / "Middlewares/Third_Party/FreeRTOS/Source"
includes = [
    "Core/Inc",
    "App/Inc",
    "Drivers/STM32F4xx_HAL_Driver/Inc",
    "Drivers/STM32F4xx_HAL_Driver/Inc/Legacy",
    "Drivers/CMSIS/Device/ST/STM32F4xx/Include",
    "Drivers/CMSIS/Include",
    "USB_HOST/App",
    "USB_HOST/Target",
    "Middlewares/ST/STM32_USB_Host_Library/Core/Inc",
    "Middlewares/ST/STM32_USB_Host_Library/Class/CDC/Inc",
    "Middlewares/Third_Party/FreeRTOS/Source/include",
    "Middlewares/Third_Party/FreeRTOS/Source/portable/GCC/ARM_CM4F",
]
flags = (["-DVIRTUAL_ADXL"] if virtual else []) + [
    "-fdebug-prefix-map=" + str(root) + "=" + os.environ.get("DEBUG_SOURCE_ROOT", str(root)),
    "-mcpu=cortex-m4",
    "-mthumb",
    "-mfpu=fpv4-sp-d16",
    "-mfloat-abi=hard",
    "-DUSE_HAL_DRIVER",
    "-DSTM32F407xx",
    "-DDEBUG",
    "-g3",
    "-Og",
    "-ffunction-sections",
    "-fdata-sections",
    "-Wall",
    "-Wextra",
    "--specs=nano.specs",
] + ["-I" + str(root / i) for i in includes]
files = (
    list((root / "Core/Src").glob("*.c"))
    + list((root / "Core/Startup").glob("*.s"))
    + list((root / "App/Src").glob("*.c"))
    + list((root / "Components").glob("*/*.c"))
)
files += [
    p
    for p in (root / "Drivers/STM32F4xx_HAL_Driver/Src").glob("*.c")
    if not p.name.endswith("_template.c")
]
files += (
    list((root / "USB_HOST").glob("*/*.c"))
    + list((root / "Middlewares/ST/STM32_USB_Host_Library").glob("Core/Src/*.c"))
    + list((root / "Middlewares/ST/STM32_USB_Host_Library").glob("Class/CDC/Src/*.c"))
)
files += [rtos / n for n in ["tasks.c", "queue.c", "list.c", "portable/GCC/ARM_CM4F/port.c"]]


def compile(p):
    obj = out / ("_".join(p.relative_to(root).parts) + ".o")
    subprocess.run([cc, *flags, "-c", str(p), "-o", str(obj)], check=True)
    return str(obj)


with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    objects = list(pool.map(compile, files))
elf = out / "STM32_Motor_Monitoring.elf"
subprocess.run(
    [
        cc,
        *flags,
        "-T" + str(root / "STM32F407VGTX_FLASH.ld"),
        "-Wl,-Map=" + str(out / "STM32_Motor_Monitoring.map"),
        "-Wl,--gc-sections",
        "--specs=nosys.specs",
        "-o",
        str(elf),
        *objects,
        "-Wl,--start-group",
        "-lc",
        "-lm",
        "-Wl,--end-group",
    ],
    check=True,
)
subprocess.run([cc.replace("gcc", "size"), str(elf)], check=True)
subprocess.run(
    [cc.replace("gcc", "objcopy"), "-O", "binary", str(elf), str(elf.with_suffix(".bin"))],
    check=True,
)
print("BUILD PASS:", elf)
