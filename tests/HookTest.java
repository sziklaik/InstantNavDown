package de.robv.android.xposed;

import android.os.Handler;
import android.view.*;
import de.robv.android.xposed.XC_MethodHook.MethodHookParam;
import de.robv.android.xposed.callbacks.XC_LoadPackage;
import dev.nav.Hook;
import static de.robv.android.xposed.XposedBridge.hooks;
import static android.view.MotionEvent.*;

/** Exercises the real Java callbacks with controlled SystemUI and platform doubles. */
public class HookTest {
    static int checks;
    static void check(boolean b) {
        if (!b) throw new AssertionError("Check " + (checks + 1));
        checks++;
    }

    static class Key extends View {
        int mCode, ups;
        final Runnable mCheckLongPress = () -> {};
        boolean sendFails;
        Key(int code) { mCode = code; }
        boolean onTouchEvent(MotionEvent e) { return true; }
        private void sendEvent(int action, int flags) {
            if (sendFails) throw new IllegalStateException();
            if (action == 1 && flags == 0) ups++;
        }
    }

    static class NoSender extends View {
        int mCode = 4;
        Runnable mCheckLongPress = () -> {};
        boolean onTouchEvent(MotionEvent e) { return true; }
        void sendEvent(int action, long flags) { throw new AssertionError(); }
    }

    static class BadCode extends View {
        String mCode;
        Runnable mCheckLongPress;
        boolean onTouchEvent(MotionEvent e) { return true; }
    }

    static class BadTimer extends View {
        int mCode;
        Object mCheckLongPress;
        boolean onTouchEvent(MotionEvent e) { return true; }
    }

    static class Inherited extends Key { Inherited() { super(3); } }
    static class Bar {
        boolean mScreenPinningActive;
        Handler mHandler = new Handler();
        Runnable mOnVariableDurationHomeLongClick = () -> {};
        void updateScreenPinningGestures() {}
        boolean onHomeTouch(View v, MotionEvent e) { return false; }
    }

    static void install(Class<?> key, Class<?> bar, String pkg) {
        hooks.clear();
        XposedHelpers.states.clear();
        XposedHelpers.key = key;
        XposedHelpers.bar = bar;
        XC_LoadPackage.LoadPackageParam p = new XC_LoadPackage.LoadPackageParam();
        p.packageName = pkg;
        p.classLoader = HookTest.class.getClassLoader();
        new Hook().handleLoadPackage(p);
    }

    static MethodHookParam param(Object caller, Object... args) {
        MethodHookParam p = new MethodHookParam();
        p.thisObject = caller;
        p.args = args;
        return p;
    }

    static boolean event(View v, int action, long t, boolean accepted, boolean error) throws Throwable {
        MethodHookParam p = param(v, new MotionEvent(action, t));
        XC_MethodHook hook = hooks.get("onTouchEvent");
        hook.beforeHookedMethod(p);
        if (!p.skip) {
            p.failed = error;
            p.result = accepted;
            if (action == ACTION_DOWN) v.setPressed(true);
        }
        hook.afterHookedMethod(p);
        return p.skip;
    }

    static boolean touch(View v, int action, long t) throws Throwable {
        return event(v, action, t, true, false);
    }

    static void pin(Bar bar, boolean pinned) throws Throwable {
        bar.mScreenPinningActive = pinned;
        hooks.get("updateScreenPinningGestures").afterHookedMethod(param(bar));
    }

    static void homeTimer(Bar bar, View v, long time) throws Throwable {
        MethodHookParam p = param(bar, v, new MotionEvent(ACTION_DOWN, time));
        p.result = false;
        hooks.get("onHomeTouch").afterHookedMethod(p);
    }

    public static void main(String[] args) throws Throwable {
        String ui = "com.android.systemui";
        install(Key.class, Bar.class, "example.app");
        check(hooks.isEmpty());
        for (Class<?> invalid : new Class<?>[] {BadCode.class, BadTimer.class, Inherited.class, null}) {
            install(invalid, null, ui);
            check(hooks.isEmpty());
        }
        install(NoSender.class, null, ui);
        NoSender no = new NoSender();
        touch(no, ACTION_DOWN, 0);
        check(!touch(no, ACTION_UP, 0) && no.removals == 0);
        no.mCode = 0;
        touch(no, ACTION_DOWN, 1);
        check(touch(no, ACTION_UP, 1) && no.clicks == 1);
        for (String location : new String[] {".statusbar.policy.KeyButtonView",
                ".navigationbar.views.buttons.KeyButtonView", ".navigationbar.buttons.KeyButtonView"}) {
            XposedHelpers.keyName = ui + location;
            install(Key.class, Bar.class, ui);
            check(hooks.size() == 3);
        }

        for (int code : new int[]{3, 4, 187}) {
            Key k = new Key(code);
            check(!touch(k, ACTION_DOWN, 5));
            check(k.ups == 1 && k.removals == 1 && k.notifications == 1 && k.clicks == 0);
            check(!touch(k, ACTION_MOVE, 5));
            check(touch(k, ACTION_UP, 5) && !k.pressed && k.removals == 1);
            check(!touch(k, ACTION_UP, 5));
            touch(k, ACTION_DOWN, 6);
            check(touch(k, ACTION_CANCEL, 6) && !k.pressed && k.ups == 2);
            check(k.res.lookups == 0);
        }
        for (String name : new String[]{"recent_apps", "recent_apps_button", "recents",
                "recents_button", "recent_button", "nav_recent", "navigation_recent", "navigation_recent_apps"}) {
            Key k = new Key(0);
            k.res.name = name;
            for (int i = 0; i < 10; i++) {
                touch(k, ACTION_DOWN, i);
                check(touch(k, ACTION_UP, i));
            }
            check(k.ups == 0 && k.clicks == 10 && k.res.lookups == 1 && k.notifications == 0);
            k.id++;
            k.res.name = "ime_switcher";
            touch(k, ACTION_DOWN, 20);
            check(!touch(k, ACTION_UP, 20) && k.res.lookups == 2);
        }
        for (int i = 0; i < 6; i++) {
            Key k = new Key(i == 0 ? 42 : 0);
            if (i == 1) k.res.name = null;
            if (i == 2) k.id = View.NO_ID;
            if (i == 3) k.res.pkg = "other";
            if (i == 4) k.res.type = "layout";
            if (i == 5) k.id = 0;
            touch(k, ACTION_DOWN, 5);
            check(!touch(k, ACTION_UP, 5) && k.removals == 0 && k.clicks == 0 && k.ups == 0);
        }
        Key recents = new Key(0), back = new Key(4), home = new Key(3);
        recents.clickWorks = false;
        touch(recents, ACTION_DOWN, 1);
        check(!touch(recents, ACTION_UP, 1) && recents.removals == 0);
        back.sendFails = true;
        touch(back, ACTION_DOWN, 1);
        check(!touch(back, ACTION_UP, 1) && back.removals == 0);
        back.sendFails = false;
        event(back, ACTION_DOWN, 2, false, false);
        check(!touch(back, ACTION_UP, 2) && back.ups == 0);
        event(back, ACTION_DOWN, 3, true, true);
        check(!touch(back, ACTION_UP, 3) && back.ups == 0);
        back.notificationFails = true;
        touch(back, ACTION_DOWN, 4);
        touch(home, ACTION_DOWN, 4);
        check(!touch(back, ACTION_UP, 3));
        check(touch(home, ACTION_CANCEL, 4) && touch(back, ACTION_UP, 4));
        touch(back, ACTION_DOWN, 7);
        touch(back, ACTION_DOWN, 8);
        check(!touch(back, ACTION_UP, 7) && touch(back, ACTION_UP, 8));
        back.ctx.am.mode = 2;
        touch(back, ACTION_DOWN, 9);
        check(!touch(back, ACTION_UP, 9));
        Bar bar = new Bar();
        pin(bar, true);
        homeTimer(bar, home, 10);
        recents.clickWorks = true;
        for (Key k : new Key[]{home, back, recents}) {
            int old = k.removals;
            touch(k, ACTION_DOWN, 10);
            check(!touch(k, ACTION_UP, 10) && k.removals == old);
        }
        check(bar.mHandler.removed == null);
        pin(bar, false);
        int lookups = home.ctx.am.calls;
        homeTimer(bar, home, 11);
        touch(home, ACTION_DOWN, 11);
        check(bar.mHandler.removed == bar.mOnVariableDurationHomeLongClick);
        check(touch(home, ACTION_UP, 11) && home.ctx.am.calls == lookups);
        bar.mHandler.removed = null;
        homeTimer(bar, home, 12);
        home.sendFails = true;
        touch(home, ACTION_DOWN, 12);
        check(!touch(home, ACTION_UP, 12) && bar.mHandler.removed == null);
        System.out.println("Passed " + checks + " checks");
    }
}
