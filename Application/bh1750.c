#include "bh1750.h"

HAL_StatusTypeDef ls_send_command(uint8_t command) {
    return HAL_I2C_Master_Transmit(&hi2c1, 0x23<<1, &command,  1, 100);
}
HAL_StatusTypeDef ls_init(void) {
    return ls_send_command(0x13);
}
HAL_StatusTypeDef ls_read_raw(uint16_t *raw_light) {
    uint8_t rx[2] = {0};
    HAL_StatusTypeDef status = HAL_I2C_Master_Receive(
        &hi2c1,
        0x23 <<1,
        rx,
        2,
        100
    );
    if(status == HAL_OK) {
        *raw_light = (rx[0] << 8) | rx[1];
    }
    return status;
}
HAL_StatusTypeDef ls_power_down(void) {
    return ls_send_command(0x00);
}