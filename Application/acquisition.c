#include "acquisition.h"
#include "imu.h"
#include "main.h"
#include "cmsis_os2.h"
#include "stm32l4xx_hal_def.h"
#include <stddef.h>
#include "bh1750.h"
#include "stm32l4xx_hal_gpio.h"

#define IMU_DRDY_TIMEOUT_TICKS 50U
#define LS_SAMPLE_PERIOD_TICKS 100U

static osThreadId_t imu_task_handle = NULL;
static osEventFlagsId_t acquisition_events = NULL;
static osThreadId_t light_task_handle = NULL;

#define IMU_DATA_READY (1U << 0)
volatile uint32_t imu_interrupt_count = 0;
// IMU Interrupt handler
void HAL_GPIO_EXTI_Callback(uint16_t gpio_pin) {
    if (gpio_pin == IMU_INT1_Pin) {
        imu_interrupt_count++;
        if(imu_task_handle != NULL) {
            osThreadFlagsSet(imu_task_handle, IMU_DATA_READY);
        }
    }
}
// IMU acquisition task
static void imu_task(void *argument) {
    acquisition_window_t *window = argument;

    while (1) {
        // Wait for permission to start acquisition
        osEventFlagsWait(
            acquisition_events,
            IMU_START,
            osFlagsWaitAll,
            osWaitForever
        );

        window->IMU_Count = 0;
        int16_t dummy[3];

        osThreadFlagsClear(IMU_DATA_READY);

        if (HAL_GPIO_ReadPin(IMU_INT1_GPIO_Port, IMU_INT1_Pin) == GPIO_PIN_SET) {

            if (imu_read_acceleration(dummy) != HAL_OK) {
                osEventFlagsSet(acquisition_events, IMU_READY);
                continue;
            }
        }

        // Collect measurements
        for (uint32_t i = 0; i < IMU_SAMPLE_COUNT; i++) {

            uint32_t flags = 0;

            while (HAL_GPIO_ReadPin(IMU_INT1_GPIO_Port, IMU_INT1_Pin) == GPIO_PIN_RESET) {

                flags = osThreadFlagsWait(
                    IMU_DATA_READY,
                    osFlagsWaitAny,
                    IMU_DRDY_TIMEOUT_TICKS
                );

                if (flags & osFlagsError) {
                    break;
                }
            }

            if (flags & osFlagsError) {
                break;
            }

            HAL_StatusTypeDef status = imu_read_acceleration(window->IMU_Samples[i]);

            if (status == HAL_OK) {
                window->IMU_Count++;
            } else {
                break;
            }
        }

        // Signal that acquisition has finished
        osEventFlagsSet(acquisition_events, IMU_READY);
    }
}
static void light_task(void *argument) {
    acquisition_window_t *window = argument;

    while (1) {
        // Wait for LIGHT_START
        osEventFlagsWait(
            acquisition_events,
            LIGHT_START,
            osFlagsWaitAll,
            osWaitForever
        );

        window->LS_Count = 0;

        uint32_t next_tick = osKernelGetTickCount();

        for (uint32_t i = 0; i < LS_SAMPLE_COUNT; i++) {

            // Read light measurement
            HAL_StatusTypeDef status = ls_read_raw(&window->LS_Samples[i]);
            
            if (status == HAL_OK) {
                window->LS_Count++;
            } else {
                break;
            }
            // Wait until the next sampling instant
            if (i + 1 < LS_SAMPLE_COUNT) {
                next_tick += LS_SAMPLE_PERIOD_TICKS;
                osDelayUntil(next_tick);
            }
        }

        // Signal LIGHT_READY
        osEventFlagsSet(acquisition_events, LIGHT_READY);
    }
}
static const osThreadAttr_t imu_task_attributes = {
    .name = "imuTask",
    .priority = osPriorityAboveNormal,
    .stack_size = 512
};
static const osThreadAttr_t light_task_attributes = {
    .name = "lightTask",
    .priority = osPriorityNormal,
    .stack_size = 512
};

HAL_StatusTypeDef acquisition_init(acquisition_window_t *window) {
    
    acquisition_events = osEventFlagsNew(NULL);
    if(acquisition_events == NULL) {
        return HAL_ERROR;
    }

    imu_task_handle = osThreadNew(imu_task, window, &imu_task_attributes);
    if(imu_task_handle == NULL) {
        osEventFlagsDelete(acquisition_events);
        acquisition_events = NULL;
        return HAL_ERROR;
    }

    light_task_handle = osThreadNew(light_task, window, &light_task_attributes);
    if (light_task_handle == NULL) {
        osThreadTerminate(imu_task_handle);
        imu_task_handle = NULL;

        osEventFlagsDelete(acquisition_events);
        acquisition_events = NULL;

        return HAL_ERROR;
    }

    return HAL_OK;
}

HAL_StatusTypeDef acquisition_collect(void) {
    uint32_t flags = osEventFlagsSet(acquisition_events, IMU_START | LIGHT_START);

    if(flags & osFlagsError) {
        return HAL_ERROR;
    }

    flags = osEventFlagsWait(acquisition_events, IMU_READY | LIGHT_READY, osFlagsWaitAll, osWaitForever);

    if(flags & osFlagsError) {
        return HAL_ERROR;
    }
    return HAL_OK;
}

