#ifndef IMU_CALIBRATION_H
#define IMU_CALIBRATION_H

// Measured on this PBL shield in the 2026-12-16 wake investigation.
// Values are in LSM6DSV16BX native axis order and units of 2^-10 g.
// A stationary register sweep showed positive settings add to the output.
// These values therefore have the opposite sign to the fitted bias.
// Recalibrate if the shield is replaced.
#define IMU_BOARD_OFFSET_X (-13)
#define IMU_BOARD_OFFSET_Y (16)
#define IMU_BOARD_OFFSET_Z (-17)

#endif
