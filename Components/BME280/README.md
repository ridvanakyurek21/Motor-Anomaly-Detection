# BME280 component v1.2.0

This is a platform separation of the working v1.1.0 driver, not a new sensor
algorithm. Defaults, calibration decoding, compensation arithmetic, register
sequence, error mappings and blocking behavior are retained.

| Files | Responsibility |
|---|---|
| `bme280.h/.c` | Portable sensor state, configuration, calibration, compensation, polling policy |
| `bme280_stm32.h/.c` | HAL I2C transfers, address shifting, HAL status mapping, HAL tick/delay |

The core includes no STM32/HAL headers. It uses copied read/write/tick/delay
callbacks, accepts unshifted 7-bit addresses and passes the original timeout
budget to each transfer. No allocation, log output or shared mutable globals.

## Existing STM32 code

Replace the application's `#include "bme280.h"` with
`#include "bme280_stm32.h"`. The old calls stay the same:

```c
#include "bme280_stm32.h"
static BME280_Handle_t sensor;
static BME280_Data_t measurement;

/* hi2c1 must already be initialized. */
BME280_Status_t result = BME280_Init(&sensor, &hi2c1, BME280_I2C_ADDR_PRIMARY);
if (result == BME280_OK) {
    result = BME280_ReadData(&sensor, &measurement);
}
```

`BME280_STM32_Init` is an explicit alias for the same initialization behavior.
Configure/GetDefaultConfig/ReadData signatures and data units are unchanged.
No BME test or sensor access has been added back to the project's NTC-only main.

Rebuild all consumers: the handle now contains a callback table and therefore
has a different binary size. Its diagnostic `i2c` field is now `void *` and is
not dereferenced by the core. Applications must treat handle fields as
read-only driver state. Normal STM32 Init/Configure/ReadData calling code needs
only the include change. Code dereferencing `handle.i2c` must instead retain its
own typed HAL handle. No blanket binary compatibility is claimed.

For another platform, include only `bme280.h` and initialize with
`BME280_InitWithBus`. Implement all four callbacks; context may be NULL if not
needed. Reinitialization with `&handle.bus` is supported. Tick must advance in
milliseconds (including during I/O), wrapping modulo 2^32; delay must not return
early. Bus callbacks return BME280_Status_t and enforce their transfer timeout.

## Preserved behavior and limitations

Defaults: temperature/pressure/humidity X1, filter off, standby 1000ms, normal
mode. All channels are required. Forced mode triggers in ReadData, delays by the
original conversion estimate, then polls status. Normal mode waits for an active
conversion and can return the same completed sample again. Sleep rejects reads.
NOT_READY (-8) identifies raw reset/skipped markers, as in v1.1.0.

HAL_BUSY/HAL_ERROR still map to ERROR_I2C; HAL_TIMEOUT maps to ERROR_TIMEOUT.
There are no additional readiness checks or HAL peripheral reinitializations.
Configuration bus failure invalidates the handle; recover with Init. Read
failures preserve output and normally allow retry. Outputs are valid only on OK.
Use main/task context, a running tick, and external bus/handle serialization.

The original 2ms reset delay, 100ms transfer/NVM budgets and 200ms measurement
polling budget are retained. These are not a single end-to-end API deadline.
Callback indirection adds minor CPU overhead; exact wall-clock machine timing
is not claimed identical. No sensor protocol/compensation changes are intended.

## Reproducible verification

```sh
sh Tests/BME280/run.sh
sh Tests/BME280/run_equivalence.sh
BME280_TEST_OPT=-O2 sh Tests/BME280/run_equivalence.sh
```

Frozen original files are stored verbatim as `.txt` under
`Tests/BME280/reference_v1_1_0`, so CubeIDE will not compile a duplicate driver.
The equivalence runner copies them to a temporary directory and changes only
symbol/include names to link the old and new versions into the same executable.
It uses strict warnings and UndefinedBehaviorSanitizer.

35,265 comparisons cover:

- All 15,000 valid oversampling/filter/standby/mode combinations.
- 20,000 generated raw vectors, both addresses, positive/negative humidity
  calibration coefficients and humidity clamp behavior.
- Failure positions during initialization, configuration and normal/forced
  reads, HAL error/busy/timeout mapping, partial RX and partial TX behavior.
- Wrong chip ID, invalid calibration, raw reset markers, NVM/measurement stalls,
  timeout budgets, tick wraparound and invalid arguments/configuration.

Each case compares exact output float bits, status codes, common handle state,
final register bytes, every I2C read/write (address/register/length/payload and
transfer timeout), every delay duration, simulated tick values and tick-call
counts. The compensation algorithm block is also text-identical to the frozen
version. Tests additionally cover invalid callbacks, context-free callbacks and
reinitialization via the copied callback interface.

The suite establishes equivalence in the tested model, not proof for all inputs,
electrical behavior or actual hardware timing. The previously working hardware
version was the baseline; the refactor has not been retested on a physical BME280.
