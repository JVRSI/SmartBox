#include "imu.h"

HAL_StatusTypeDef imu_read_register(
    uint8_t reg,
    uint8_t *value
) {
    uint8_t tx[2] = {reg | 0x80, 0x00};
    uint8_t rx[2] = {0};

    // Select IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_RESET);

    // Exchange two bytes
    HAL_StatusTypeDef status =
        HAL_SPI_TransmitReceive(
            &hspi2, tx, rx, 2, 100
        );

    // Deselect IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_SET);

    if (status == HAL_OK) {
        *value = rx[1];
    }

    return status;
}