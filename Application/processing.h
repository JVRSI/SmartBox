#ifndef PROCESSING_H
#define PROCESSING_H

#include "acquisition.h"
#include <stdbool.h>

typedef struct {
    bool box_open;
    bool motion_detected;
    bool impact_detected;
    int16_t peak_acceleration;
} processing_result_t;

#endif