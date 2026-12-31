# Instant Nav Down

Instant Nav Down is an LSPosed module for Android's three-button navigation bar. Back, Home and Recents activate as soon as your finger touches the button. There is no settings screen, launcher icon or background service.

The action is immediate, so sliding off the button cannot undo it. Long presses on these buttons are disabled during normal use. When screen pinning is active, the module leaves navigation to SystemUI so the system's unpin gesture remains available.

## Install

1. Download the APK from [Releases](https://github.com/sziklaik/InstantNavDown/releases). **For v1.0 or v1.1, uninstall the old APK first.** The signing key changed in v1.2.
2. Install the APK and enable Instant Nav Down in LSPosed.
3. Select only **System UI** (`com.android.systemui`).
4. Restart SystemUI or reboot.

To restore the original behavior, disable the module in LSPosed and reboot.

## Compatibility

Requires root, LSPosed and a SystemUI implementation based on Android's `KeyButtonView`. Earlier versions were tested on a REDMAGIC 9 Pro running Android 14 and REDMAGIC OS 9. The v1.2 logic was checked against that SystemUI build and tested with simulated touch events. Device and ROM compatibility can vary.

The module keeps the original touch-down handler. It sends a matching key-up for Home, Back and key-based Recents, or calls the existing Recents click listener through `performClick()`. It suppresses the matching release or cancellation only after handling that press. The module does not change animation settings or replace SystemUI.

## Build and verify

Use a JDK (17 recommended), Python 3.9+, Bash, curl, Android SDK Command-line Tools (latest), Platform 35 and Build Tools 35.0.0. Set `ANDROID_HOME` to your SDK directory.

```sh
bash tests/run.sh
python3 build_module.py
python3 build_module.py --verify out/InstantNavDown-1.2.apk
```

The build compiles [src/Hook.java](src/Hook.java) with the Xposed API 82 on the compile classpath only. D8 produces the DEX. The local test doubles are excluded from the APK. The build downloads pinned copies of the Xposed API and the public AOSP testkey into a temporary directory, checks them, signs with v1, v2 and v3, then verifies the APK.

The AOSP testkey is public. Anyone can sign an APK with it. Verify the SHA-256 digest of your download against this repository's release asset.
