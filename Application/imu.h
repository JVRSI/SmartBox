#ifndef IMU_H
#define IMU_H

#include "main.h"

HAL_StatusTypeDef imu_read_register(
    uint8_t reg,
    uint8_t *value
);

#endif