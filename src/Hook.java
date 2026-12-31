package dev.nav;

import android.view.MotionEvent;
import android.view.View;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/** Reference source for the generated DEX. */
public final class Hook extends XC_MethodHook implements IXposedHookLoadPackage {
    private static final int RECENTS_ID = 0x7f0b08b0;

    @Override
    public void handleLoadPackage(XC_LoadPackage.LoadPackageParam p) {
        if (!"com.android.systemui".equals(p.packageName)) return;
        XposedHelpers.findAndHookMethod(
                "com.android.systemui.navigationbar.buttons.KeyButtonView",
                p.classLoader,
                "onTouchEvent",
                MotionEvent.class,
                this);
    }

    private boolean isTarget(View v) {
        int code = XposedHelpers.getIntField(v, "mCode");
        return code == 3 || code == 4 || (code == 0 && v.getId() == RECENTS_ID);
    }

    private void cancelLongPress(View v) {
        Runnable r = (Runnable) XposedHelpers.getObjectField(v, "mCheckLongPress");
        v.removeCallbacks(r);
    }

    private void fireDown(View v) {
        int code = XposedHelpers.getIntField(v, "mCode");
        if (code == 3 || code == 4) {
            XposedHelpers.callMethod(v, "sendEvent", 1, 0);
            v.sendAccessibilityEvent(1);
        } else if (code == 0 && v.getId() == RECENTS_ID) {
            View.OnClickListener l = (View.OnClickListener)
                    XposedHelpers.getObjectField(v, "mOnClickListener");
            if (l != null) {
                l.onClick(v);
                v.sendAccessibilityEvent(1);
            }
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
