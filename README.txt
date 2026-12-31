Instant Nav Down 1.0

Target
  Red Magic 9 Pro, Android 14, SystemUI build supplied by the user.
  SystemUI SHA-256: eb6509f3ecacad6e71b6c9ef57e10dbd6e0bc2026596ed6808b46ab3898862d7

LSPosed scope
  com.android.systemui

Behavior
  Home (KEYCODE_HOME / mCode 3): sends the matching key-up immediately after the original key-down.
  Back (KEYCODE_BACK / mCode 4): same.
  Recents (resource id 0x7f0b08b0): invokes the original SystemUI click listener on ACTION_DOWN.
  ACTION_UP/ACTION_CANCEL are swallowed for those three buttons.
  The long-press callback is removed immediately.

Install
  1. Install InstantNavDown-1.0.apk.
  2. Enable it in LSPosed.
  3. Scope it ONLY to System UI / com.android.systemui. The APK declares this as its recommended scope.
  4. Force-stop/restart SystemUI or reboot.

Recovery
  If SystemUI behaves incorrectly, disable the module in LSPosed and reboot.

Compatibility
  The Recents resource id is intentionally pinned to the supplied SystemUI APK. After a RedMagic OS update, verify the module against the new SystemUI before enabling it.
