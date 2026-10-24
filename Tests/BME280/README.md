# BME280 regression tests

From project root:

```sh
sh Tests/BME280/run.sh
sh Tests/BME280/run_equivalence.sh
BME280_TEST_OPT=-O2 sh Tests/BME280/run_equivalence.sh
```

Requires GCC, Python 3 and UndefinedBehaviorSanitizer support. No hardware needed.
Fake HAL is scoped to this directory and is not linked into the firmware.

The unit runner covers reference compensation values, initialization order,
invalid parameters, failures, timeout/tick rollover, sleep/forced modes, preserved
output, signed calibration and the portable callback interface.

The equivalence runner compares the frozen pre-refactor v1.1.0 driver with the
current core+STM32 adapter in 35,265 scenarios, including 15,000 configuration
combinations and 20,000 generated data vectors. It compares output bits, state,
registers, complete I2C/delay traces and simulated timing.

The `.txt` reference files are exact snapshots; do not update them merely to
make a regression pass. They are compiled in a temporary folder with renamed
symbols. See `Components/BME280/README.md` for compatibility and scope.
