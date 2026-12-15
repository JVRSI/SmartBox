#ifndef PROCESSING_H
#define PROCESSING_H

#include "acquisition.h"
#include <stdbool.h>

typedef struct {
    bool motion_detected;
    bool impact_detected;
    float peak_acceleration;
    float rms_acceleration;
} processing_result_t;
processing_result_t process_A(const acquisition_window_t *window);
processing_result_t process_B(const acquisition_window_t *window);
bool process_light(const acquisition_window_t *window, bool previous_box_open);
#endif