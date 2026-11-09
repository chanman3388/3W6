#pragma once

/* ------------------------------------------------------------------------
 * Cirque Pinnacle, 23 mm (TM023023), wired to the SW17 trackball pads.
 *
 *   pad    VCC   SDA   SCL   INT   GND
 *   Cirque VDD   SDA   SCL   DR    GND
 *
 * The pads are on net I2C_*_R, so this only works on the RIGHT half unless
 * you bodge I2C_SDA_R<->I2C_SDA_L and I2C_SCL_R<->I2C_SCL_L.
 *
 * HARDWARE PREREQUISITE: this board has no regulator and pulls SDA/SCL to
 * +5 V via R3/R4. Cirque GPIO is not 5 V tolerant. Remove R7 and R8 on the
 * Cirque module before connecting it, or add a 3.3 V LDO + level shifter.
 * See docs/cirque/README.md.
 * ------------------------------------------------------------------------ */

#define CIRQUE_PINNACLE_DIAMETER_MM 23

/* Default address. PCA9555 is at 0x20, so no conflict. */
#define CIRQUE_PINNACLE_ADDR 0x2A

/* rev2 leaves the trackball INT pad unconnected (3W6.sch: NoConn ~ 5950 5950),
 * so there is no data-ready line and the driver polls. Deliberately NOT
 * defining POINTING_DEVICE_MOTION_PIN. */

/* Tap-to-click, since SW17 is consumed by the trackpad. */
#define CIRQUE_PINNACLE_TAP_ENABLE
#define CIRQUE_PINNACLE_SECONDARY_TAP_ENABLE

/* --- tuning knobs, adjust once it is physically mounted ---
 *
 * Rotation depends on which way the FPC tail ends up pointing:
 *   #define POINTING_DEVICE_ROTATION_90
 *   #define POINTING_DEVICE_ROTATION_180
 *   #define POINTING_DEVICE_ROTATION_270
 *
 * Attenuation defaults to 4X. A 23 mm pad under a thin plate overlay may want
 * less attenuation (more sensitivity):
 *   #define CIRQUE_PINNACLE_ATTENUATION EXTREG__TRACK_ADCCONFIG__ADC_ATTENUATE_2X
 *
 * 23 mm is small, so expect to lean on CPI plus the mouse layer rather than
 * crossing the screen in one swipe:
 *   #define POINTING_DEVICE_CPI 800
 */

/* Auto mouse layer: raise _MOUSE while the pad is in use.
 * The target layer is set by name in keymap.c (keyboard_post_init_user),
 * not via AUTO_MOUSE_DEFAULT_LAYER, since config.h is included before the
 * layer enum exists. */
#define POINTING_DEVICE_AUTO_MOUSE_ENABLE
#define AUTO_MOUSE_TIME 650
