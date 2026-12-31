package android.app;
public class ActivityManager {
    public static final int LOCK_TASK_MODE_NONE = 0;
    public int mode, calls;
    public int getLockTaskModeState() { calls++; return mode; }
}
