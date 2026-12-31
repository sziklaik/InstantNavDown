package de.robv.android.xposed;
import java.lang.reflect.Field;
import java.util.*;
public final class XposedHelpers {
    static Class<?> key, bar;
    static String keyName = "com.android.systemui.navigationbar.buttons.KeyButtonView";
    static final Map<Object, Object> states = new WeakHashMap<>();
    public static Class<?> findClassIfExists(String name, ClassLoader loader) {
        if (name.equals(keyName)) return key;
        return name.equals("com.android.systemui.navigationbar.NavigationBar") ? bar : null;
    }
    public static Field findFieldIfExists(Class<?> type, String name) {
        for (Class<?> c = type; c != null; c = c.getSuperclass()) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (NoSuchFieldException ignored) {}
        }
        return null;
    }
    public static Object getAdditionalInstanceField(Object target, String name) { return states.get(target); }
    public static Object setAdditionalInstanceField(Object target, String name, Object value) {
        return states.put(target, value);
    }
}
