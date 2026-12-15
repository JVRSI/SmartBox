#include "app_main.h"
#include "acquisition.h"
#include "imu.h"
#include "bh1750.h"
#include "main.h"
#include "cmsis_os2.h"

#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>

#define IMU_WHO_AM_I_REGISTER 0x0F
#define IMU_EXPECTED_ID 0x71

// Set to 0 to restore the original acceleration/light polling demo.
#ifndef SMARTBOX_VERIFY_IMU_INTERRUPT
#define SMARTBOX_VERIFY_IMU_INTERRUPT 1
#endif

#if SMARTBOX_VERIFY_IMU_INTERRUPT
static void verify_imu_interrupt(void) {
  enum {
    IF_CFG = 0x03, INT1_CTRL = 0x0D, CTRL1 = 0x10, CTRL3 = 0x12,
    CTRL4 = 0x13, CTRL8 = 0x17, INTERNAL_FREQ_FINE = 0x4F
  };
  uint8_t route, odr, burst, mode, polarity, scale, freq_fine;
  if (imu_read_register(INT1_CTRL, &route) != HAL_OK ||
      imu_read_register(CTRL1, &odr) != HAL_OK ||
      imu_read_register(CTRL3, &burst) != HAL_OK ||
      imu_read_register(CTRL4, &mode) != HAL_OK ||
      imu_read_register(IF_CFG, &polarity) != HAL_OK ||
      imu_read_register(CTRL8, &scale) != HAL_OK ||
      imu_read_register(INTERNAL_FREQ_FINE, &freq_fine) != HAL_OK) {
    printf("Error: IMU interrupt configuration readback failed\r\n");
    return;
  }
  printf("IMU readback INT1_CTRL=%02X CTRL1=%02X CTRL3=%02X CTRL4=%02X "
         "IF_CFG=%02X CTRL8=%02X INTERNAL_FREQ_FINE=%d\r\n",
         (unsigned)route, (unsigned)odr, (unsigned)burst, (unsigned)mode,
         (unsigned)polarity, (unsigned)scale, (int)(int8_t)freq_fine);
  if (route != 0x01 || odr != 0x05 || (burst & 0x04) == 0 ||
      (mode & 0x02) != 0 || (polarity & 0x10) != 0 || (scale & 0x03) != 0x01) {
    printf("Error: unexpected IMU interrupt configuration\r\n");
    return;
  }

  const uint32_t tick_hz = osKernelGetTickFreq();
  printf("IMU tick_hz=%" PRIu32 "\r\n", tick_hz);
  printf("ms,irq,ok,fail,missed,level,irq_mHz,acq_mHz,n,dt_sum,dt_min,dt_max\r\n");

  // Let INT1 latch, then clear it by level even if its edge was already seen
  // or occurred before EXTI was armed. Keep the startup read out of the rates.
  osDelay((tick_hz + 39U) / 40U);
  int16_t xyz[3];
  unsigned startup_high = HAL_GPIO_ReadPin(IMU_INT1_GPIO_Port, IMU_INT1_Pin);
  uint32_t handled = imu_interrupt_count;
  HAL_StatusTypeDef startup_status = HAL_OK;
  if (startup_high) {
    startup_status = imu_read_acceleration(xyz);
  }
  unsigned after_clear = HAL_GPIO_ReadPin(IMU_INT1_GPIO_Port, IMU_INT1_Pin);
  printf("IMU startup INT1=%u read_status=%u INT1_after=%u\r\n",
         startup_high, (unsigned)startup_status, after_clear);

  uint32_t report_count = handled;
  uint32_t report_tick = osKernelGetTickCount();
  uint32_t last_sample = report_tick;
  uint32_t reads = 0, failures = 0, missed = 0, level_reads = 0;
  uint32_t intervals = 0, dt_sum = 0, dt_min = UINT32_MAX, dt_max = 0;
  bool have_sample = false;

  for (;;) {
    const GPIO_PinState level = HAL_GPIO_ReadPin(IMU_INT1_GPIO_Port, IMU_INT1_Pin);
    const uint32_t count = imu_interrupt_count;
    const uint32_t pending = count - handled;
    if (pending || level == GPIO_PIN_SET) {
      // Reading XYZ consumes one latched notification. A high pin also lets
      // us retry after a failed SPI read, when another rising edge cannot occur.
      handled = count;
      if (pending > 1) {
        missed += pending - 1;
      }
      if (imu_read_acceleration(xyz) == HAL_OK) {
        const uint32_t sample_tick = osKernelGetTickCount();
        reads++;
        level_reads += (pending == 0);
        if (have_sample) {
          const uint32_t dt = sample_tick - last_sample;
          dt_sum += dt;
          intervals++;
          if (dt < dt_min) {
            dt_min = dt;
          }
          if (dt > dt_max) {
            dt_max = dt;
          }
        }
        last_sample = sample_tick;
        have_sample = true;
      } else {
        failures++;
      }
    }

    const uint32_t now = osKernelGetTickCount();
    const uint32_t elapsed = now - report_tick;
    if (elapsed >= tick_hz) {
      const uint32_t edges = count - report_count;
      const uint32_t irq_mhz = (uint64_t)edges * tick_hz * 1000U / elapsed;
      const uint32_t acq_mhz = (uint64_t)reads * tick_hz * 1000U / elapsed;
      printf("%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32
             ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32
             ",%" PRIu32 ",%" PRIu32 "\r\n",
             (uint32_t)((uint64_t)elapsed * 1000U / tick_hz), edges, reads,
             failures, missed, level_reads, irq_mhz, acq_mhz, intervals,
             dt_sum, intervals ? dt_min : 0, dt_max);
      report_tick = now;
      report_count = count;
      reads = failures = missed = level_reads = 0;
      intervals = dt_sum = dt_max = 0;
      dt_min = UINT32_MAX;
    }
    osDelay(1);
  }
}
#endif
static acquisition_window_t aw = {0};
void app_main(void) {
  HAL_GPIO_WritePin(IMU_CS_GPIO_Port, IMU_CS_Pin, GPIO_PIN_SET);
  printf("SmartBox initialized\r\n");

  uint8_t who_am_i = 0;
  if (imu_read_register(IMU_WHO_AM_I_REGISTER, &who_am_i) != HAL_OK) {
    printf("Error: IMU identification communication failed\r\n");
    return;
  }

  if (who_am_i != IMU_EXPECTED_ID) {
    printf("Error: unexpected IMU ID 0x%02X (expected 0x%02X)\r\n",
           (unsigned int)who_am_i, (unsigned int)IMU_EXPECTED_ID);
    return;
  }

  printf("IMU identified: 0x%02X\r\n", (unsigned int)who_am_i);
  if (imu_init() != HAL_OK) {
    printf("Error: IMU initialization failed\r\n");
    return;
  }

  if(acquisition_init(&aw) != HAL_OK) {
    printf("Error: acquisition init failed\r\n");
    return;
  }

#if SMARTBOX_VERIFY_IMU_INTERRUPT
  if (imu_enable_data_ready_interrupt() != HAL_OK) {
    printf("Error: enabling IMU data-ready interrupt failed\r\n");
    return;
  }
  verify_imu_interrupt();
#else
  if (ls_init() != HAL_OK) {
    printf("Error: light sensor initialization failed\r\n");
    return;
  }
  osDelay(25);

  while (1) {
    int16_t buf[3] = {0};
    if (imu_read_acceleration(buf) == HAL_OK) {
      printf("X: %d, Y: %d, Z: %d\r\n", buf[0], buf[1], buf[2]);
    } else {
      printf("Error: IMU acceleration communication failed\r\n");
    }
    uint16_t raw_light = 0;
    if (ls_read_raw(&raw_light) == HAL_OK) {
      printf("Light raw: %u\r\n", (unsigned int)raw_light);
    } else {
      printf("Error: light sensor communication failed\r\n");
    }
    osDelay(100);
  }
#endif
}
