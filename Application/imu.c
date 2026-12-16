#include "imu.h"
#include "imu_calibration.h"

#define IMU_CTRL1            0x10U
#define IMU_CTRL4            0x13U
#define IMU_CTRL8            0x17U
#define IMU_CTRL9            0x18U
#define IMU_Z_OFS_USR        0x73U
#define IMU_XL_POWER_DOWN    0x00U
#define IMU_XL_60_HZ_HP      0x05U
#define IMU_XL_FULL_SCALE_4G 0x01U
#define IMU_DRDY_MASK        (1U << 3)
#define IMU_USR_OFF_W        (1U << 1)
#define IMU_USR_OFF_ON_OUT   (1U << 0)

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

static HAL_StatusTypeDef imu_configure_offsets(void) {
    // The LSM6DSV16BX offset registers are in sensor-native Z, Y, X order.
    static const int8_t offsets[] = {
        IMU_BOARD_OFFSET_Z, IMU_BOARD_OFFSET_Y, IMU_BOARD_OFFSET_X
    };
    for (uint8_t i = 0; i < sizeof(offsets); i++) {
        HAL_StatusTypeDef status = imu_write_register(IMU_Z_OFS_USR + i, (uint8_t)offsets[i]);
        if (status != HAL_OK) {
            return status;
        }
    }

    uint8_t ctrl9;
    HAL_StatusTypeDef status = imu_read_register(IMU_CTRL9, &ctrl9);
    if (status != HAL_OK) {
        return status;
    }
    // Apply the measured shield calibration to the outputs at 2^-10 g per step.
    return imu_write_register(IMU_CTRL9, (ctrl9 & ~IMU_USR_OFF_W) | IMU_USR_OFF_ON_OUT);
}

HAL_StatusTypeDef imu_init(void) {
    HAL_StatusTypeDef status = imu_power_down();
    if (status != HAL_OK) {
        return status;
    }

    status = imu_write_register(IMU_CTRL8, IMU_XL_FULL_SCALE_4G);
    if (status != HAL_OK) {
        return status;
    }

    status = imu_configure_offsets();
    if (status != HAL_OK) {
        return status;
    }

    uint8_t ctrl4;
    status = imu_read_register(IMU_CTRL4, &ctrl4);
    if (status != HAL_OK) {
        return status;
    }

    // AN5845 §4.3.1: keep INT1 masked until the accelerometer filter settles.
    // Leave the latched data-ready mode used by the acquisition task intact.
    status = imu_write_register(IMU_CTRL4, ctrl4 | IMU_DRDY_MASK);
    if (status != HAL_OK) {
        return status;
    }

    // AN5845 requires at least 300 us in power-down before selecting an HP ODR.
    HAL_Delay(1);
    return imu_wake_up();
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
    return imu_write_register(IMU_CTRL1, IMU_XL_POWER_DOWN);
}

HAL_StatusTypeDef imu_wake_up(void) {
    // Called after the power-down dwell (1 ms at init, 5 seconds in production).
    // Drain the previously latched output before enabling fresh, masked DRDY.
    int16_t stale[3];
    HAL_StatusTypeDef status = imu_read_acceleration(stale);
    if (status != HAL_OK) {
        return status;
    }

    return imu_write_register(IMU_CTRL1, IMU_XL_60_HZ_HP);
}
