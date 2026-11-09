/* 3w6 rev2 + Cirque Pinnacle trackpad.
 *
 * Derived from the stock `default` keymap. The only layout change is at
 * LAYOUT index 35 (matrix [7,2]) -- the outermost right thumb -- which is
 * physically occupied by the trackpad and so has no switch. In the stock
 * keymap that position was LALT_T(KC_DEL); KC_DEL is still reachable on
 * _NAV, and Alt moves onto the mouse layer's thumb.
 *
 * See docs/cirque/README.md for the hardware side.
 */

#include QMK_KEYBOARD_H

enum layers
{
    _ALPHA_QWERTY = 0,
    _ALPHA_COLEMAK,
    _SYM,
    _NAV,
    _NUM,
    _CFG,
    _MOUSE,
};

/* SW17 is the trackpad, not a switch. */
#define TRKPAD XXXXXXX

const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {

    [_ALPHA_QWERTY] = LAYOUT(
        KC_Q,         KC_W,    KC_E,    KC_R,    KC_T,                               KC_Y,    KC_U,    KC_I,    KC_O,    KC_P,
        KC_A,         KC_S,    KC_D,    KC_F,    KC_G,                               KC_H,    KC_J,    KC_K,    KC_L,    KC_SCLN,
        LSFT_T(KC_Z), KC_X,    KC_C,    KC_V,    KC_B,                               KC_N,    KC_M,    KC_COMM, KC_DOT,  RSFT_T(KC_SLSH),
                 LCTL_T(KC_ESC), LT(_NUM,KC_SPC), LT(_NAV, KC_TAB),    LT(_SYM, KC_BSPC), KC_ENT, TRKPAD
    ),
    [_ALPHA_COLEMAK] = LAYOUT(
        KC_Q,         KC_W,    KC_F,    KC_P,    KC_G,                               KC_J,    KC_L,    KC_U,    KC_Y,    KC_QUOT,
        KC_A,         KC_R,    KC_S,    KC_T,    KC_D,                               KC_H,    KC_N,    KC_E,    KC_I,    KC_O,
        LSFT_T(KC_Z), KC_X,    KC_C,    KC_V,    KC_B,                               KC_K,    KC_M,    KC_COMM, KC_DOT,  RSFT_T(KC_SCLN),
                 LCTL_T(KC_ENT), LT(_NUM,KC_SPC), LT(_NAV, KC_TAB),    LT(_SYM, KC_BSPC), KC_ENT, TRKPAD
    ),
    [_SYM] = LAYOUT(
        KC_GRV , KC_CIRC,   KC_AT,  KC_DLR, KC_TILD,                                 KC_AMPR, KC_EXLM, KC_PIPE, KC_UNDS, KC_HASH,
        KC_SLSH, KC_LBRC, KC_LCBR, KC_LPRN,  KC_EQL,                                 KC_ASTR, KC_RPRN, KC_RCBR, KC_RBRC, KC_BSLS,
        _______, KC_QUES, KC_PLUS, KC_PERC, XXXXXXX,                                 XXXXXXX, XXXXXXX, KC_MINS, XXXXXXX, _______,
                                     XXXXXXX, MO(_CFG), XXXXXXX,       XXXXXXX, XXXXXXX, TRKPAD
    ),
    [_NAV] = LAYOUT(
        XXXXXXX, KC_VOLD, KC_MUTE, KC_VOLU, XXXXXXX,                                 XXXXXXX, KC_PGDN,   KC_UP, KC_PGUP,  KC_DEL,
        KC_MPRV, KC_MPLY, KC_MSTP, KC_MNXT, XXXXXXX,                                 KC_HOME, KC_LEFT, KC_DOWN, KC_RGHT,  KC_END,
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,
                                     XXXXXXX, XXXXXXX, XXXXXXX,        XXXXXXX, MO(_CFG), TRKPAD
    ),
    [_NUM] = LAYOUT(
        XXXXXXX,  KC_F9, KC_F10, KC_F11, KC_F12,                                     KC_PPLS,  KC_P7,  KC_P8,  KC_P9, KC_PSLS,
        XXXXXXX,  KC_F5,  KC_F6,  KC_F7,  KC_F8,                                     KC_P0,    KC_P4,  KC_P5,  KC_P6, KC_PDOT,
        XXXXXXX,  KC_F1,  KC_F2,  KC_F3,  KC_F4,                                     KC_PMNS,  KC_P1,  KC_P2,  KC_P3, KC_PAST,
                                     XXXXXXX, XXXXXXX, XXXXXXX,        KC_PEQL, KC_PENT, TRKPAD
    ),
    [_CFG] = LAYOUT(
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 XXXXXXX, XXXXXXX, XXXXXXX, DF(_ALPHA_QWERTY), DF(_ALPHA_COLEMAK),
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,
                                     XXXXXXX, XXXXXXX, XXXXXXX,        XXXXXXX, XXXXXXX, TRKPAD
    ),
    /* Raised automatically while the trackpad is in use (see
     * keyboard_post_init_user below). Buttons sit under the right hand;
     * the left home row carries mods so you can ctrl/shift-click. */
    [_MOUSE] = LAYOUT(
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 KC_WH_L, KC_WH_D, KC_WH_U, KC_WH_R, XXXXXXX,
        KC_LGUI, KC_LALT, KC_LCTL, KC_LSFT, XXXXXXX,                                 XXXXXXX, KC_BTN1, KC_BTN3, KC_BTN2, XXXXXXX,
        XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,                                 XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX, XXXXXXX,
                                     XXXXXXX, XXXXXXX, XXXXXXX,        KC_BTN1, KC_LALT, TRKPAD
    ),
};

/* Auto-engage the mouse layer while the pad is in use, using QMK's built-in
 * auto mouse layer feature. AUTO_MOUSE_DEFAULT_LAYER is deliberately not set
 * in config.h -- config.h is included before the `layers` enum exists, so the
 * layer is set here by name instead of hardcoding an index. */
void keyboard_post_init_user(void) {
    set_auto_mouse_layer(_MOUSE);
    set_auto_mouse_enable(true);
}
