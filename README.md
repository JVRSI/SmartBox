# SmartBox

SmartBox is an ETH Embedded Systems mini-project for activity and tamper detection.
The target is an STM32 Nucleo-L476RG with the ETH PBL Shield. Later milestones
will use the shield IMU over SPI2 and an external BH1750 over I2C1.

## Milestone 0

The firmware initializes the board at 80 MHz, prints `SmartBox initialized`
on USART2, and toggles PBL Shield LED1 (PB6) every 500 ms.
USART2 uses the ST-LINK virtual COM port at 115200 baud, 8 data bits, no parity,
one stop bit, and no flow control.

## Layout

- `Core/` holds the application entry point and generated STM32 support.
- `Drivers/` contains CMSIS-Core, STM32 device headers, and HAL/LL.
- `cmake/` holds the cross toolchain and CubeMX build configuration.
- `SmartBox.ioc` records the CubeMX configuration.
- `startup_stm32l476xx.s` and `STM32L476RGTx_FLASH.ld` are the GCC startup and linker inputs.

## Build and flash

Use CMake 3.22 or newer, Ninja, and the GNU Arm Embedded toolchain
(`arm-none-eabi-gcc` on PATH). STM32CubeCLT 1.22.0 provides the tools used for
verification, including GCC 14.3.1. Run from the project root.

CMake downloads Arm CMSIS-DSP 1.16.2 on the first configure of each build
directory. For an offline build, pass
`-DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP=/path/to/extracted/CMSIS-DSP-1.16.2`
when configuring.

```sh
cmake --preset Debug
cmake --build --preset Debug
cmake --preset Release
cmake --build --preset Release
```

To program the board, connect the ST-LINK USB port and run STM32CubeProgrammer.

```sh
STM32_Programmer_CLI -c port=SWD -w build/Debug/SmartBox.elf -v -rst
```

Use `build/Release/SmartBox.elf` for the Release image.

## Next milestone

Verify the startup message and heartbeat on the board, then reuse the LAB09
LSM6DSV16BX driver with a blocking HAL SPI adapter and bring up the BH1750.
The next milestone prints acceleration and light readings over USART2.
