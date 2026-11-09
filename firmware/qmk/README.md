# QMK overlay for the Cirque build

A keymap-level overlay, so it drops into an unmodified `qmk_firmware` checkout
without forking the `3w6` keyboard definition.

```sh
cp -r firmware/qmk/keymaps/cirque <qmk_firmware>/keyboards/3w6/keymaps/cirque
qmk compile -kb 3w6/rev2 -km cirque
```

`POINTING_DEVICE_ENABLE` and `POINTING_DEVICE_DRIVER` are both settable from a
keymap `rules.mk`, which is why no keyboard-level changes are needed.

## Before you flash

Read `docs/cirque/README.md` first. The blocking hardware item is that this
board has no regulator — SDA/SCL are pulled to +5 V by R3/R4 and the `VCC`
trackball pad is the 5 V rail, while Cirque GPIO is **not** 5 V tolerant.
Remove R7/R8 on the Cirque module, or add a 3.3 V LDO plus level shifter.

Also note the pads are on net `I2C_*_R`, so the trackpad works on the **right
half** only.

## What changed from `default`

- LAYOUT index 35 (matrix `[7,2]`, outermost right thumb) is `XXXXXXX` — that
  position is physically the trackpad. It was `LALT_T(KC_DEL)`; `KC_DEL` is
  still on `_NAV`, and Alt is on the `_MOUSE` thumb.
- Added `_MOUSE`, raised automatically by QMK's auto mouse layer feature.
- Tap-to-click and corner secondary-tap enabled, since the switch under the
  pad is gone.

## Tuning once mounted

In `config.h`:

- `POINTING_DEVICE_ROTATION_*` — depends which way the FPC tail points
- `CIRQUE_PINNACLE_ATTENUATION` — defaults to 4X; a thin plate overlay may
  want 2X
- `POINTING_DEVICE_CPI` — 23 mm is small, so expect to run this higher than
  you would on a 40 mm pad

If it does not enumerate at all, set `CIRQUE_PINNACLE_REACHABLE_CALIBRATION`
and watch the console, and check the pad is actually on 0x2A.

## Flash budget

The ATmega32U4 has 32 KB and the stock board already carries a custom matrix
(`CUSTOM_MATRIX = lite` + `matrix.c`). `LTO_ENABLE = yes` is set for this
reason. If it overflows, drop `CIRQUE_PINNACLE_SECONDARY_TAP_ENABLE` first,
then reduce the `_MOUSE` layer. Note `MOUSEKEY_ENABLE` is what makes the
`KC_BTN*` / `KC_WH_*` keycodes work, so dropping it costs you the button and
wheel keys even though pointer movement and tap-to-click would still function.
