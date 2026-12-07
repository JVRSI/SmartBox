#include "app_main.h"
#include "imu.h"
#include "bh1750.h"
#include "main.h"
#include "cmsis_os2.h"

#include <stdio.h>

#define IMU_WHO_AM_I_REGISTER 0x0F
#define IMU_EXPECTED_ID 0x71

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
}
