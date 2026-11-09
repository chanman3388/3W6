# Cirque Pinnacle trackpad on the rev2 trackball pads.
#
# The 3w6 is NOT a QMK split: one ATmega32U4 plus a PCA9555 expander on the
# other half. The trackpad is just another device on the single TWI bus, so
# SPLIT_POINTING_ENABLE / POINTING_DEVICE_RIGHT must NOT be set.
POINTING_DEVICE_ENABLE = yes
POINTING_DEVICE_DRIVER = cirque_pinnacle_i2c

MOUSEKEY_ENABLE = yes

# 32 KB of flash on the 32U4, and the board already carries a custom matrix.
LTO_ENABLE = yes
