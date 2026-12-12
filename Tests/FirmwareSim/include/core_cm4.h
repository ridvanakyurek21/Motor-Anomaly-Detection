/* Firmware simulator: pick the host cmsis_gcc.h (this directory) before the real Cortex-M4 core header, whose
 * own "cmsis_compiler.h" -> "cmsis_gcc.h" include is then skipped by the include guard. */
#ifndef FWSIM_CORE_CM4_WRAPPER
#define FWSIM_CORE_CM4_WRAPPER
#include "cmsis_gcc.h"
#include "../../../Drivers/CMSIS/Include/core_cm4.h"
#endif
