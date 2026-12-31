package dev.nav;

import android.app.ActivityManager;
import android.content.Context;
import android.content.res.Resources;
import android.os.Handler;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.accessibility.AccessibilityEvent;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;

import de.robv.android.xposed.IXposedHookLoadPackage;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import de.robv.android.xposed.XposedHelpers;
import de.robv.android.xposed.callbacks.XC_LoadPackage;

/** Runs only inside SystemUI. No Activity, service or background thread. */
public final class Hook implements IXposedHookLoadPackage {
    private static final String SYSTEM_UI = "com.android.systemui";
    private static final String STATE = "dev.nav.InstantNavDown.press";
    private static final Object[] UP_ARGS = {KeyEvent.ACTION_UP, 0};

    // Modern SystemUI already tracks this. Older ROMs use ActivityManager on DOWN.
    private volatile Boolean pinned;

    @Override public void handleLoadPackage(XC_LoadPackage.LoadPackageParam p) {
        if (!SYSTEM_UI.equals(p.packageName)) return;
        ClassLoader loader = p.classLoader;
        for (String name : new String[] {
                ".navigationbar.buttons.KeyButtonView",
                ".navigationbar.views.buttons.KeyButtonView",
                ".statusbar.policy.KeyButtonView"}) {
            try {
                Class<?> type = XposedHelpers.findClassIfExists(SYSTEM_UI + name, loader);
                if (type != null && View.class.isAssignableFrom(type)) installKeys(type);
            } catch (RuntimeException | LinkageError ignored) {
                // A vendor placeholder must not prevent probing the next implementation.
            }
        }
        for (String name : new String[] {
                ".navigationbar.NavigationBar", ".navigationbar.views.NavigationBar",
                ".statusbar.phone.NavigationBarFragment"}) {
            try {
                Class<?> type = XposedHelpers.findClassIfExists(SYSTEM_UI + name, loader);
                if (type != null) installBar(type);
            } catch (RuntimeException | LinkageError ignored) {
                // Optional integration. Button handling also works without this class.
            }
        }
    }

    private static Field field(Class<?> owner, String name, Class<?> type) {
        Field f = XposedHelpers.findFieldIfExists(owner, name);
        return f != null && !Modifier.isStatic(f.getModifiers())
                && type.isAssignableFrom(f.getType()) ? f : null;
    }

    private static Method method(Class<?> owner, String name, Class<?> result, Class<?>... args) {
        try {
            Method m = owner.getDeclaredMethod(name, args);
            if (m.getReturnType() != result || Modifier.isStatic(m.getModifiers())
                    || Modifier.isAbstract(m.getModifiers())) return null;
            m.setAccessible(true);
            return m;
        } catch (NoSuchMethodException | SecurityException ignored) {
            return null;
        }
    }

    private void installKeys(Class<?> type) {
        // Never hook an inherited View.onTouchEvent globally.
        Method touch = method(type, "onTouchEvent", boolean.class, MotionEvent.class);
        Field code = field(type, "mCode", int.class);
        Field timer = field(type, "mCheckLongPress", Runnable.class);
        if (touch == null || code == null || timer == null) return;
        Method send = null;
        for (Class<?> c = type; c != null && c != View.class && send == null; c = c.getSuperclass()) {
            send = method(c, "sendEvent", void.class, int.class, int.class);
        }
        // Some ROMs have a click-only Recents button but no compatible key sender.
        XposedBridge.hookMethod(touch, new Keys(code, timer, send));
    }

    private void installBar(Class<?> type) {
        Field pin = field(type, "mScreenPinningActive", boolean.class);
        Method update = method(type, "updateScreenPinningGestures", void.class);
        if (pin != null && update != null) {
            XposedBridge.hookMethod(update, new XC_MethodHook() {
                @Override protected void afterHookedMethod(MethodHookParam p) {
                    try {
                        pinned = p.hasThrowable() ? null : Boolean.valueOf(pin.getBoolean(p.thisObject));
                    } catch (IllegalAccessException | RuntimeException e) {
                        pinned = null;
                    }
                }
            });
        }
        Method home = method(type, "onHomeTouch", boolean.class, View.class, MotionEvent.class);
        Field handler = field(type, "mHandler", Handler.class);
        Field task = field(type, "mOnVariableDurationHomeLongClick", Runnable.class);
        if (home == null || handler == null || task == null) return;
        // The listener runs before KeyButtonView. Only associate its timer here.
        // Leave the timer intact until this exact Home press has been handled.
        XposedBridge.hookMethod(home, new XC_MethodHook() {
            @Override protected void afterHookedMethod(MethodHookParam p) {
                MotionEvent e = (MotionEvent) p.args[1];
                if (e.getActionMasked() != MotionEvent.ACTION_DOWN || p.hasThrowable()
                        || !Boolean.FALSE.equals(p.getResult())) return;
                Press s = state((View) p.args[0]);
                if (s.home == null || s.home.owner.get() != p.thisObject) {
                    s.home = new HomeTimer(p.thisObject, handler, task);
                }
                s.homeDown = e.getDownTime();
            }
        });
    }

    private static final class HomeTimer {
        final WeakReference<Object> owner;
        final Field handler, task;
        HomeTimer(Object bar, Field handler, Field task) {
            this.owner = new WeakReference<>(bar);
            this.handler = handler;
            this.task = task;
        }
        void cancel() throws IllegalAccessException {
            Object bar = owner.get();
            if (bar == null) return;
            Handler h = (Handler) handler.get(bar);
            Runnable r = (Runnable) task.get(bar);
            if (h != null && r != null) h.removeCallbacks(r);
        }
    }

    private boolean isPinned(View v) {
        Boolean known = pinned;
        if (known != null) return known;
        ActivityManager am = (ActivityManager) v.getContext().getSystemService(Context.ACTIVITY_SERVICE);
        return am == null || am.getLockTaskModeState() != ActivityManager.LOCK_TASK_MODE_NONE;
    }

    // Xposed holds weak keys. Never keep a strong reference back to a button or bar.
    private static Press state(View v) {
        Press s = (Press) XposedHelpers.getAdditionalInstanceField(v, STATE);
        if (s == null) {
            s = new Press();
            XposedHelpers.setAdditionalInstanceField(v, STATE, s);
        }
        return s;
    }

    private static final class Press {
        long completed = -1;
        long homeDown = -1;
        HomeTimer home;
        int cachedId = View.NO_ID;
        boolean recents;

        boolean isRecents(View v) {
            int id = v.getId();
            if (id == View.NO_ID || id == 0) return false;
            if (id != cachedId) {
                recents = matchesRecents(v.getResources(), id);
                cachedId = id;
            }
            return recents;
        }
    }

    private static boolean matchesRecents(Resources res, int id) {
        try {
            // Resolve the existing ID directly instead of trying up to eight lookups.
            switch (res.getResourceEntryName(id)) {
                case "recent_apps": case "recent_apps_button": case "recents":
                case "recents_button": case "recent_button": case "nav_recent":
                case "navigation_recent": case "navigation_recent_apps":
                    return "id".equals(res.getResourceTypeName(id))
                            && SYSTEM_UI.equals(res.getResourcePackageName(id));
                default: return false;
            }
        } catch (Resources.NotFoundException e) {
            return false;
        }
    }

    private final class Keys extends XC_MethodHook {
        private final Field code, timer;
        private final Method send;
        Keys(Field code, Field timer, Method send) {
            this.code = code;
            this.timer = timer;
            this.send = send;
        }

        @Override protected void beforeHookedMethod(MethodHookParam p) {
            MotionEvent e = (MotionEvent) p.args[0];
            int action = e.getActionMasked();
            if (action != MotionEvent.ACTION_UP && action != MotionEvent.ACTION_CANCEL) return;
            View v = (View) p.thisObject;
            Press s = (Press) XposedHelpers.getAdditionalInstanceField(v, STATE);
            if (s == null || s.completed < 0 || s.completed != e.getDownTime()) return;
            s.completed = -1;
            p.setResult(Boolean.TRUE);
            v.setPressed(false);
        }

        @Override protected void afterHookedMethod(MethodHookParam p) {
            MotionEvent e = (MotionEvent) p.args[0];
            if (e.getActionMasked() != MotionEvent.ACTION_DOWN) return;
            View v = (View) p.thisObject;
            Press s = state(v);
            s.completed = -1;
            if (p.hasThrowable() || !Boolean.TRUE.equals(p.getResult())) return;
            try {
                int key = code.getInt(v);
                boolean click = key == KeyEvent.KEYCODE_UNKNOWN;
                if (click) {
                    if (!s.isRecents(v)) return;
                } else if (send == null || (key != KeyEvent.KEYCODE_BACK
                        && key != KeyEvent.KEYCODE_HOME && key != KeyEvent.KEYCODE_APP_SWITCH)) {
                    return;
                }
                if (isPinned(v)) return;
                Runnable longPress = (Runnable) timer.get(v);
                if (longPress == null) return;

                if (click) {
                    if (!v.performClick()) return;
                } else {
                    send.invoke(v, UP_ARGS);
                }
                // Commit before cleanup: a failed accessibility notification must
                // never cause a second activation on release.
                s.completed = e.getDownTime();
                v.removeCallbacks(longPress);
                if (key == KeyEvent.KEYCODE_HOME && s.home != null && s.homeDown == s.completed) {
                    s.home.cancel();
                }
                if (!click) v.sendAccessibilityEvent(AccessibilityEvent.TYPE_VIEW_CLICKED);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError ignored) {
                // Without a completed action the stock release path remains intact.
            }
        }
    }
}
