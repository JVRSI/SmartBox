#include "app_main.h"
#include "main.h"

#include <stdio.h>

void app_main(void) {
  printf("SmartBox initialized\r\n");

  while (1) {
    HAL_GPIO_TogglePin(LED_1_GPIO_Port, LED_1_Pin);
    HAL_Delay(500);
  }
}
