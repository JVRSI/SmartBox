#ifndef IMU_H
#define IMU_H

#include "main.h"
#include "stm32l4xx_hal_def.h"

HAL_StatusTypeDef imu_read_register(
    uint8_t reg,
    uint8_t *value
);
HAL_StatusTypeDef imu_write_register(
    uint8_t reg,
    uint8_t value
);

HAL_StatusTypeDef imu_init(void);
HAL_StatusTypeDef imu_read_acceleration(int16_t *buf);
#endif