package dev.nav;

import android.view.MotionEvent;
import android.view.View;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/** Reference source for the generated DEX. */
public final class Hook extends XC_MethodHook implements IXposedHookLoadPackage {
    private static final String[] KEY_BUTTON_CLASSES = {
            "com.android.systemui.navigationbar.buttons.KeyButtonView",
            "com.android.systemui.navigationbar.views.buttons.KeyButtonView",
            "com.android.systemui.statusbar.policy.KeyButtonView"
    };

    private static final String[] RECENTS_NAMES = {
            "recent_apps", "recent_apps_button", "recents", "recents_button",
            "recent_button", "nav_recent", "navigation_recent", "navigation_recent_apps"
    };

    @Override
    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam p) {
        if (!"com.android.systemui".equals(p.packageName)) return;
        for (String name : KEY_BUTTON_CLASSES) hookClass(name, p.classLoader);
    }

    private void hookClass(String name, ClassLoader cl) {
        Class<?> c = XposedHelpers.findClassIfExists(name, cl);
        if (c == null) return;
        if (XposedHelpers.findFieldIfExists(c, "mCode") == null) return;
        if (XposedHelpers.findFieldIfExists(c, "mCheckLongPress") == null) return;
        XposedHelpers.findAndHookMethod(c, "onTouchEvent", MotionEvent.class, this);
    }

    private boolean isRecents(View v) {
        int viewId = v.getId();
        if (viewId == 0) return false;
        for (String name : RECENTS_NAMES) {
            int id = v.getResources().getIdentifier(name, "id", "com.android.systemui");
            if (id != 0 && id == viewId) return true;
        }
        return false;
    }

    private boolean isTarget(View v) {
        int code = XposedHelpers.getIntField(v, "mCode");
        return code == 3 || code == 4 || code == 187 || (code == 0 && isRecents(v));
    }

    private void cancelLongPress(View v) {
        Runnable r = (Runnable) XposedHelpers.getObjectField(v, "mCheckLongPress");
        v.removeCallbacks(r);
    }

    private void fireDown(View v) {
        int code = XposedHelpers.getIntField(v, "mCode");
        if (code == 3 || code == 4 || code == 187) {
            XposedHelpers.callMethod(v, "sendEvent", 1, 0);
            v.sendAccessibilityEvent(1);
        } else if (code == 0 && isRecents(v)) {
            v.performClick();
        }
    }

    @Override
    protected void beforeHookedMethod(MethodHookParam p) {
        MotionEvent e = (MotionEvent) p.args[0];
        int action = e.getActionMasked();
        if (action != MotionEvent.ACTION_UP && action != MotionEvent.ACTION_CANCEL) return;
        View v = (View) p.thisObject;
        if (!isTarget(v)) return;
        v.setPressed(false);
        cancelLongPress(v);
        p.setResult(true);
    }

    @Override
    protected void afterHookedMethod(MethodHookParam p) {
        MotionEvent e = (MotionEvent) p.args[0];
        if (e.getActionMasked() != MotionEvent.ACTION_DOWN) return;
        View v = (View) p.thisObject;
        if (!isTarget(v)) return;
        cancelLongPress(v);
        fireDown(v);
    }
}
