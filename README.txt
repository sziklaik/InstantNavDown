Instant Nav Down 1.1

Purpose
  Makes the classic 3-button SystemUI navigation react on touch-down instead of finger release.

LSPosed scope
  com.android.systemui

Behavior
  Home (KEYCODE_HOME / mCode 3): completes the key press immediately on ACTION_DOWN.
  Back (KEYCODE_BACK / mCode 4): same.
  Recents: resolves common SystemUI recents resource names at runtime and invokes performClick() on ACTION_DOWN.
  KEYCODE_APP_SWITCH / mCode 187 is also supported when an OEM uses it for Recents.
  ACTION_UP/ACTION_CANCEL are swallowed for matched navigation buttons.
  The long-press callback is removed immediately.

Compatibility strategy
  Tries these known AOSP KeyButtonView class locations:
    - com.android.systemui.navigationbar.buttons.KeyButtonView
    - com.android.systemui.navigationbar.views.buttons.KeyButtonView
    - com.android.systemui.statusbar.policy.KeyButtonView
  It only hooks a found class if mCode and mCheckLongPress are present.
  Recents IDs are resolved dynamically by resource name; no device-specific numeric resource ID is embedded.

Tested
  Red Magic 9 Pro / Android 14 / RedMagic OS SystemUI supplied by the user.

Install
  1. Install InstantNavDown-1.1.apk over 1.0 (same package/signing key).
  2. Enable it in LSPosed.
  3. Scope it ONLY to System UI / com.android.systemui.
  4. Restart SystemUI or reboot.

Recovery
  If SystemUI behaves incorrectly, disable the module in LSPosed and reboot.

Notes
  This is compatibility-oriented, not a guarantee for every OEM ROM. OEMs that replace KeyButtonView entirely or rename the Recents resource beyond the included aliases will not be hooked correctly.
