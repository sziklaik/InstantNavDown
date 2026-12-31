package de.robv.android.xposed;
public abstract class XC_MethodHook {
    public class Unhook {}
    public static final class MethodHookParam {
        public Object[] args;
        public Object thisObject, result;
        public boolean skip, failed;
        public boolean hasThrowable() { return failed; }
        public Object getResult() { return result; }
        public void setResult(Object r) { result = r; skip = true; }
    }
    protected void beforeHookedMethod(MethodHookParam p) throws Throwable {}
    protected void afterHookedMethod(MethodHookParam p) throws Throwable {}
}
