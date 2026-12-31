package de.robv.android.xposed;
import java.lang.reflect.Member;
import java.util.HashMap;
import java.util.Map;
public final class XposedBridge {
    static final Map<String, XC_MethodHook> hooks = new HashMap<>();
    public static XC_MethodHook.Unhook hookMethod(Member member, XC_MethodHook hook) {
        hooks.put(member.getName(), hook);
        return null;
    }
}
