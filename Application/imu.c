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
HAL_StatusTypeDef imu_write_register(
    uint8_t reg,
    uint8_t value
) {
    uint8_t tx[2] = {reg & ~(0x80), value};

    // Select IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_RESET);

    // Exchange two bytes
    HAL_StatusTypeDef status =
        HAL_SPI_Transmit(
            &hspi2, tx, 2, 100
        );

    // Deselect IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_SET);


    return status;
}

HAL_StatusTypeDef imu_init(void) {
    uint8_t setCTRL1 = 0b00000101; 
    uint8_t setCTRL8 = 0b00000001;
    
    HAL_StatusTypeDef status = imu_write_register(0x17, setCTRL8);
    if (status == HAL_OK) {
        status = imu_write_register(0x10, setCTRL1);
    }
    
    return status;
}
HAL_StatusTypeDef imu_read_acceleration(int16_t *buf) {
    uint8_t tx[7] = {0x28 | 0x80, 0x00, 0x00, 0x00, 0x00,0x00, 0x00};
    uint8_t rx[7] = {0};
    // Select IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_RESET);
    HAL_StatusTypeDef status =
        HAL_SPI_TransmitReceive(
            &hspi2, tx, rx, 7, 100
        );
    // Deselect IMU
    HAL_GPIO_WritePin(IMU_CS_GPIO_Port,
                      IMU_CS_Pin,
                      GPIO_PIN_SET);

    if(status == HAL_OK) {
        buf[0] = (rx[6] << 8) | rx[5];
        buf[1] = (rx[4] << 8) | rx[3];
        buf[2] = (rx[2] << 8) | rx[1];
    }

    return status;
}

HAL_StatusTypeDef imu_enable_data_ready_interrupt(void) {
    return imu_write_register(0x0D, 1);
}
HAL_StatusTypeDef imu_power_down(void) {
    return imu_write_register(0x10, 0x00);
}

HAL_StatusTypeDef imu_wake_up(void) {
    return imu_write_register(0x10, 0x05);
}