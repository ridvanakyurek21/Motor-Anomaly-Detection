# Third-party components

This repository contains or depends on third-party software. Their own license
notices and copyright headers remain in the corresponding source files and
directories.

| Component | Location | License / notice |
|---|---|---|
| STM32F4xx HAL, CMSIS and board support files | `Drivers/`, `Core/` | STMicroelectronics license in source headers / STM32CubeF4 package |
| FreeRTOS | `Middlewares/Third_Party/FreeRTOS/` | MIT / FreeRTOS license in source files |
| STM32 USB Device Library | `Middlewares/ST/STM32_USB_Device_Library/` | STMicroelectronics license in source headers |
| FastAPI, Starlette, Uvicorn, Pydantic | Python dependencies | Respective upstream licenses |
| NumPy, SciPy, scikit-learn | Python dependencies | BSD-style licenses |
| pyserial | Python dependency | BSD-3-Clause |
| Flutter | `Apps/motorscope_app/` | Flutter is a separate upstream project; app code is MIT-licensed in this repository |

The MIT license in `LICENSE` applies to the MotorScope application code and
documentation authored for this repository. It does not replace the license of
any third-party component. When redistributing firmware binaries, keep the
upstream license notices that accompany the ST and FreeRTOS files.
