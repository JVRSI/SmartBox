#include "processing.h"
#include <math.h>
#include <stdbool.h>
#include "arm_math.h"

// IMU
#define ACC_SCALE        8192.0f
#define MOTION_THRESHOLD 0.025f
#define IMPACT_THRESHOLD 0.20f
// Light
#define LIGHT_SCALE       1.2f
#define OPEN_THRESHOLD    40.0f
#define CLOSED_THRESHOLD  10.0f

#define RMS_BLOCK_SIZE 30
#define RMS_THRESHOLD  0.020f

static float acceleration_deviation(const int16_t sample[3]) {
    float ax = sample[0] / ACC_SCALE;
    float ay = sample[1] / ACC_SCALE;
    float az = sample[2] / ACC_SCALE;

    return fabsf(sqrtf(ax*ax + ay*ay + az*az) - 1.0f);
}

processing_result_t process_A(const acquisition_window_t *window) {
    processing_result_t result = {0};

    for(int i = 0; i < window->IMU_Count; i++) {

        float d = acceleration_deviation(window->IMU_Samples[i]);

        if(d > MOTION_THRESHOLD) {
            result.motion_detected = true;
        }
        if(d>IMPACT_THRESHOLD) {
            result.impact_detected = true;

        }
        if(d>result.peak_acceleration) {
            result.peak_acceleration = d;
        }
    }

    return result;
}

processing_result_t process_B(const acquisition_window_t *window) {
    processing_result_t result = {0};

    float deviations[IMU_SAMPLE_COUNT];

    for(int i = 0; i < window->IMU_Count; i++) {
        deviations[i] = acceleration_deviation(window->IMU_Samples[i]);
        const float d = deviations[i];
        
        if (d > IMPACT_THRESHOLD) {
        result.impact_detected = true;
        }

        if (d > result.peak_acceleration) {
            result.peak_acceleration = d;
        }
    }
    float rms1;
    float rms2;

    arm_rms_f32(deviations, RMS_BLOCK_SIZE, &rms1);
    arm_rms_f32(&deviations[RMS_BLOCK_SIZE], RMS_BLOCK_SIZE, &rms2);
    result.rms_acceleration = fmaxf(rms1, rms2);

    if(rms1 > RMS_THRESHOLD || rms2 > RMS_THRESHOLD) {
        result.motion_detected = true;
    }

    return result;
}

bool process_light(const acquisition_window_t *window, bool previous_box_open) {
    bool box_open = previous_box_open;

    for(int i = 0; i < window->LS_Count; i++) {
        float lux = window->LS_Samples[i] / LIGHT_SCALE;
        // hysteresis
        if(lux >= OPEN_THRESHOLD) {
            box_open = true;
        } else if (lux <= CLOSED_THRESHOLD) {
            box_open = false;
        }
    }
    return box_open;
}
