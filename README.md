# SmartBox

SmartBox is an ETH Embedded Systems project that detects whether a box is open and whether it has moved or sustained an impact. It runs on a NUCLEO-L476RG at 80 MHz with the ETH PBL Shield, its onboard LSM6DSV16BX accelerometer, and an external BH1750 light sensor inside the box.

## Hardware and wiring

Mount the PBL Shield on the Nucleo and connect the BH1750 to the shield-accessible I²C bus. Keep the light sensor facing into the box, where closing the lid blocks ambient light.

| BH1750 module | NUCLEO-L476RG connection |
|---|---|
| VCC | 3.3 V |
| GND | Common ground |
| SCL | PB8 / Arduino D15, I²C1 SCL |
| SDA | PB9 / Arduino D14, I²C1 SDA |
| ADDR | Low (GND), for the 7-bit address `0x23` |

Use 3.3 V I²C pull-ups on SCL and SDA through the module or the bus wiring. The firmware configures the MCU pins as open-drain with their internal pulls disabled. [Nucleo-64 connector map](https://www.st.com/resource/en/user_manual/dm00105823-stm32-nucleo%20-64-boards-mb1136-stmicroelectronics.pdf#page=53) · [BH1750FVI datasheet](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/6165/bh1750fvi-e.pdf)

The onboard IMU uses SPI2 mode 0 at 5 MHz via PB13 (SCK), PB14 (MISO), PC3 (MOSI) and active-low PB12 (chip select). Its INT1 data-ready line connects to PA12. The accelerometer runs at 60 Hz in high-performance mode with a ±4 g range. Its calibrated offsets are specific to the tested shield and are stored in [imu_calibration.h](Application/imu_calibration.h).

## Acquisition and processing

The main FreeRTOS task coordinates an IMU task and a light task through CMSIS-RTOS2 event flags. The IMU task collects 60 three-axis samples using the data-ready interrupt. The light task reads the BH1750 in continuous low-resolution mode every 100 ms for 10 readings. Both run during the same nominal one-second acquisition window. The main task processes a window once it has both expected sample counts.

- **Box state.** Each light reading is divided by 1.2 to estimate lux. Readings at or above 40 lx set the state to open. Readings at or below 10 lx set it to closed. The current state persists between those levels and the last state in the window determines the output.
- **Algorithm A.** For each IMU sample, calculate the absolute difference between acceleration magnitude and 1 g. Any deviation above 0.015 g flags motion.
- **Algorithm B.** Take the RMS of the same deviations in two consecutive blocks of 30 samples. Either block exceeding 0.010 g flags motion.
- **Impact.** Both algorithms flag impact when any sample deviates by more than 0.20 g. They process the same IMU buffer, and the DWT cycle counter profiles each algorithm separately.

After processing, actuation, and logging, the firmware powers down both sensors and suspends the HAL timebase. FreeRTOS tickless idle runs during the 4,000-tick delay at a nominal 1 kHz RTOS tick. On wake, the firmware resumes the HAL timebase, drains the stale IMU output before restarting the accelerometer, and restarts the BH1750. The accelerometer data-ready mask suppresses unsettled samples. Acquisition resumes after a 30-tick settling delay. Brief events wholly inside the sleep interval can be missed.

## LEDs and serial output

| Shield indicator | On | Off |
|---|---|---|
| LED1 (PB6) | Light classifier reports open | Light classifier reports closed |
| LED2 (PC7) | Algorithm A reports motion or impact | Algorithm A reports neither |

Connect a serial terminal to the ST-LINK virtual COM port. Application logging uses USART2 (PA2 TX, PA3 RX) at **115200 baud, 8 data bits, no parity, one stop bit, and no flow control**. The firmware prints startup, acquisition status, lid state, both motion and impact decisions, peak deviation, Algorithm B's maximum block RMS, and execution cycles. Peak and RMS in production UART output are truncated to whole mg.

## Release build and flash

Use CMake 3.22 or newer, Ninja, and the GNU Arm Embedded toolchain with `arm-none-eabi-gcc` on `PATH`. The verified toolchain is STM32CubeCLT 1.22.0 with GCC 14.3.1. The Release preset uses `-Os -g0 -DNDEBUG`.

From the repository root, configure and build Release.

```sh
cmake --preset Release
cmake --build --preset Release
```

The first configuration fetches CMSIS-DSP 1.16.2 and checks its SHA-256. For an offline build, extract the pinned release archive on the build machine and supply the directory containing the dependency's `CMakeLists.txt`.

```sh
cmake --preset Release -DFETCHCONTENT_SOURCE_DIR_CMSIS_DSP=/absolute/path/CMSIS-DSP-1.16.2
cmake --build --preset Release
```

Connect the Nucleo's ST-LINK USB port and run STM32CubeProgrammer.

```sh
STM32_Programmer_CLI -c port=SWD mode=UR reset=HWrst freq=1000 -w build/Release/SmartBox.elf -v -rst
```

Application code lives in [Application](Application); board support and RTOS configuration live in [Core](Core). The pin configuration is recorded in [SmartBox.ioc](SmartBox.ioc). See the [experiment index](validation_smartbox/README.md) and [numerical reference](validation_smartbox/numerical-reference.md) for validation data and measurement limits.
