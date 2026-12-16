#include "main.h"

HAL_StatusTypeDef ls_send_command(uint8_t command);
HAL_StatusTypeDef ls_init(void);
HAL_StatusTypeDef ls_read_raw(uint16_t *raw_light);
HAL_StatusTypeDef ls_power_down(void);