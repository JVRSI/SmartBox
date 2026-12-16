#include "app_main.h"
#include "acquisition.h"
#include "imu.h"
#include "bh1750.h"
#include "main.h"
#include "cmsis_os2.h"
#include "processing.h"
#include "stm32l4xx_hal.h"
#include "stm32l4xx_hal_gpio.h"

#include <stdio.h>

#define IMU_WHO_AM_I_REGISTER 0x0F
#define IMU_EXPECTED_ID 0x71

static acquisition_window_t aw = {0};
static void profiling_init(void) {
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;

    DWT->CYCCNT = 0;

    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}
static void actuate(bool box_open, processing_result_t result) {
  if(box_open) {
    HAL_GPIO_WritePin(LED_1_GPIO_Port, LED_1_Pin, GPIO_PIN_SET);
  } else {
    HAL_GPIO_WritePin(LED_1_GPIO_Port, LED_1_Pin, GPIO_PIN_RESET);
  }
  if(result.motion_detected || result.impact_detected) {
    HAL_GPIO_WritePin(LED_2_GPIO_Port, LED_2_Pin, GPIO_PIN_SET);
  } else {
    HAL_GPIO_WritePin(LED_2_GPIO_Port, LED_2_Pin, GPIO_PIN_RESET);
  }
}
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

    profiling_init();
    bool box_open = false;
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
          uint32_t primask = __get_PRIMASK();
          __disable_irq();

          // Algorithm A
          uint32_t cycles_a = DWT->CYCCNT;
          processing_result_t result_A = process_A(&aw);
          cycles_a = DWT->CYCCNT - cycles_a;

          // Algorithm B
          uint32_t cycles_b = DWT->CYCCNT;
          processing_result_t result_B = process_B(&aw);
          cycles_b = DWT->CYCCNT - cycles_b;

          __set_PRIMASK(primask);

          box_open = process_light(&aw, box_open);
          actuate(box_open, result_B);
          printf("Box: %s\r\n", box_open ? "OPEN" : "CLOSED");

          printf("A: Motion=%d, Impact=%d, Peak=%ld mg\r\n",
                result_A.motion_detected,
                result_A.impact_detected,
                (long)(result_A.peak_acceleration * 1000.0f));

          printf("B: Motion=%d, Impact=%d, Peak=%ld mg\r\n",
                result_B.motion_detected,
                result_B.impact_detected,
                (long)(result_B.peak_acceleration * 1000.0f));
          printf("B: RMS=%ld mg\r\n", (long)(result_B.rms_acceleration * 1000.0f));
          printf("A: %lu cycles\r\n", (unsigned long)cycles_a);
          printf("B: %lu cycles\r\n", (unsigned long)cycles_b);

      } else {
          printf("Acquisition incomplete\r\n");
      }
      
      if (ls_power_down() != HAL_OK) {
        printf("Light sensor power down failed\r\n");
        return;
      }
      HAL_SuspendTick();
      osDelay(5000);
      HAL_ResumeTick();
      if (ls_init() != HAL_OK) {
        printf("Light sensor restart failed\r\n");
        return;
      }
      osDelay(30);
  }
}