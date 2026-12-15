#include "app_main.h"
#include "acquisition.h"
#include "imu.h"
#include "bh1750.h"
#include "main.h"
#include "cmsis_os2.h"

#include <stdio.h>

#define IMU_WHO_AM_I_REGISTER 0x0F
#define IMU_EXPECTED_ID 0x71

static acquisition_window_t aw = {0};

void app_main(void) {

    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_SET);

    printf("SmartBox initialized\r\n");

    // Identify IMU
    uint8_t who_am_i = 0;

    if (imu_read_register(IMU_WHO_AM_I_REGISTER,
                          &who_am_i) != HAL_OK ||
        who_am_i != IMU_EXPECTED_ID) {

        printf("Error: IMU identification failed\r\n");
        return;
    }

    // Initialize IMU
    if (imu_init() != HAL_OK) {
        printf("Error: IMU initialization failed\r\n");
        return;
    }

    // Initialize light sensor
    if (ls_init() != HAL_OK) {
        printf("Error: light sensor initialization failed\r\n");
        return;
    }

    // Create acquisition tasks
    if (acquisition_init(&aw) != HAL_OK) {
        printf("Error: acquisition init failed\r\n");
        return;
    }

    // Enable IMU interrupts
    if (imu_enable_data_ready_interrupt() != HAL_OK) {
        printf("Error: enabling IMU interrupt failed\r\n");
        return;
    }

    osDelay(25);

    while (1) {
      aw.ts = osKernelGetTickCount();

      HAL_StatusTypeDef status = acquisition_collect();

      if (status != HAL_OK) {
          printf("Acquisition synchronization failed\r\n");
          return;
      }

      if (aw.IMU_Count == IMU_SAMPLE_COUNT &&
          aw.LS_Count == LS_SAMPLE_COUNT) {

          printf("Acquisition successful\r\n");

      } else {
          printf("Acquisition incomplete\r\n");
      }

      printf("IMU samples: %u, Light samples: %u\r\n",
            (unsigned int)aw.IMU_Count,
            (unsigned int)aw.LS_Count);
      printf("First IMU: X=%d, Y=%d, Z=%d\r\n",
       aw.IMU_Samples[0][0],
       aw.IMU_Samples[0][1],
       aw.IMU_Samples[0][2]);

      printf("First light: %u\r\n",
            (unsigned int)aw.LS_Samples[0]);

      printf("Acquisition duration: %lu ms\r\n",
            (unsigned long)(osKernelGetTickCount() - aw.ts));
      osDelay(5000);
  }
}