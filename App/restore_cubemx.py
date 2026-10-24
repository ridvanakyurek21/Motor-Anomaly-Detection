#!/usr/bin/env python3
"""Restore manual FreeRTOS integration after CubeMX generation; then run build/tests."""

from pathlib import Path
import re
import xml.etree.ElementTree as ET

r = Path(__file__).resolve().parents[1]
p = r / "Core/Src/stm32f4xx_it.c"
s = p.read_text()
a = s.index("/* USER CODE BEGIN Includes */")
b = s.index("/* USER CODE END Includes */", a)
s = s[:a] + """/* USER CODE BEGIN Includes */
#include "FreeRTOS.h"
#include "task.h"
#include "app_board.h"
#include "app_debug.h"
extern void xPortSysTickHandler(void);
extern void PC_Link_IRQHandler(void);
""" + s[b:]
# Remove earlier non-preserved includes/declarations outside user blocks.
head = s[:a]
head = re.sub(r'#include "(?:FreeRTOS|task|app_board|app_debug)\.h"\n', "", head)
head = re.sub(r"extern void (?:xPortSysTickHandler|PC_Link_IRQHandler)\(void\);\n", "", head)
s = head + s[a:]
for name in ["SVC_Handler", "PendSV_Handler"]:
    s = re.sub(
        r"void " + name + r"\(void\)\n\{.*?\n\}",
        "/* " + name + " belongs to FreeRTOS. */",
        s,
        flags=re.S,
    )
s = re.sub(
    r"\n  if\(xTaskGetSchedulerState\(\)!=taskSCHEDULER_NOT_STARTED\) \{ xPortSysTickHandler\(\); \}",
    "",
    s,
)
s = s.replace(
    "/* USER CODE BEGIN SysTick_IRQn 1 */",
    "/* USER CODE BEGIN SysTick_IRQn 1 */\n  if(xTaskGetSchedulerState()!=taskSCHEDULER_NOT_STARTED) { xPortSysTickHandler(); }",
)
s = s.replace("  PC_Link_IRQHandler();", "  HAL_UART_IRQHandler(&huart2);")
s = re.sub(
    r"(/\* USER CODE BEGIN USART2_IRQn 0 \*/).*?(/\* USER CODE END USART2_IRQn 0 \*/)",
    r"\1\n  PC_Link_IRQHandler();\n  return;\n  \2",
    s,
    flags=re.S,
)
for name, mark in [
    ("HardFault", "HardFault_IRQn"),
    ("MemManage", "MemoryManagement_IRQn"),
    ("BusFault", "BusFault_IRQn"),
    ("UsageFault", "UsageFault_IRQn"),
    ("NMI", "NonMaskableInt_IRQn"),
]:
    s = s.replace('  AppFault("' + name + '");', "")
    s = s.replace(
        "/* USER CODE BEGIN " + mark + " 0 */",
        "/* USER CODE BEGIN " + mark + ' 0 */\n  AppFault("' + name + '");',
    )
p.write_text(s)
p = r / "Core/Src/main.c"
s = p.read_text().replace("  MX_USB_HOST_Init();", "  /* UART PC link; USB host unused. */")
p.write_text(s)
p = r / "Core/Src/stm32f4xx_hal_msp.c"
s = (
    p.read_text()
    .replace("NVIC_PRIORITYGROUP_0", "NVIC_PRIORITYGROUP_4")
    .replace("HAL_NVIC_SetPriority(USART2_IRQn, 0, 0)", "HAL_NVIC_SetPriority(USART2_IRQn, 5, 0)")
)
p.write_text(s)
p = r / ".cproject"
t = ET.parse(p)
incs = [
    "../App/Inc",
    "../Middlewares/Third_Party/FreeRTOS/Source/include",
    "../Middlewares/Third_Party/FreeRTOS/Source/portable/GCC/ARM_CM4F",
]
for opt in t.iter("option"):
    if opt.get("valueType") == "includePath":
        for inc in incs:
            if not any(v.get("value") == inc for v in opt):
                ET.SubElement(opt, "listOptionValue", {"builtIn": "false", "value": inc})
for entries in t.iter("sourceEntries"):
    for name in ["App/Src"] + [
        "Components/" + p.name for p in (r / "Components").iterdir() if p.is_dir()
    ]:
        if not any(c.get("name") == name for c in entries):
            ET.SubElement(
                entries,
                "entry",
                {"flags": "VALUE_WORKSPACE_PATH|RESOLVED", "kind": "sourcePath", "name": name},
            )
project_xml = ET.tostring(t.getroot(), encoding="unicode")
p.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<?fileVersion 4.0.0?>\n' + project_xml + "\n")
print(
    "RTOS integration restored. Refresh CubeIDE, clean/rebuild or run python3 App/build_firmware.py"
)
