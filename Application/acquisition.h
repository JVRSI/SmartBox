#ifndef ACQUISITION_H
#define ACQUISITION_H
#include "stm32l4xx_hal_def.h"
#include <stdint.h>

#define IMU_SAMPLE_RATE 60
#define LS_SAMPLE_RATE 10
#define WINDOW_DURATION_S 1
#define IMU_SAMPLE_COUNT   (IMU_SAMPLE_RATE * WINDOW_DURATION_S)
#define LS_SAMPLE_COUNT (LS_SAMPLE_RATE * WINDOW_DURATION_S)

// flags
#define IMU_READY    (1U << 0)
#define LIGHT_READY  (1U << 1)
#define IMU_START    (1U << 2)
#define LIGHT_START  (1U << 3)

typedef struct 
{
    int16_t IMU_Samples[IMU_SAMPLE_COUNT][3];
    uint16_t LS_Samples[LS_SAMPLE_COUNT];
    uint8_t IMU_Count;
    uint8_t LS_Count;
    uint32_t ts;

}acquisition_window_t;


HAL_StatusTypeDef acquisition_init(acquisition_window_t *window);
HAL_StatusTypeDef acquisition_collect(void);

extern volatile uint32_t imu_interrupt_count;

#endif
