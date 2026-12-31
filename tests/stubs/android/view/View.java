package android.view;
import android.content.Context;
import android.content.res.Resources;
public class View {
    public static final int NO_ID = -1;
    public final Resources res = new Resources();
    public final Context ctx = new Context();
    public int id = 0x7f0b08b0, clicks, notifications, removals;
    public boolean pressed, clickWorks = true, notificationFails;
    public int getId() { return id; }
    public Context getContext() { return ctx; }
    public Resources getResources() { return res; }
    public void setPressed(boolean state) { pressed = state; }
    public boolean performClick() { clicks++; return clickWorks; }
    public boolean removeCallbacks(Runnable r) { removals++; return true; }
    public void sendAccessibilityEvent(int event) {
        if (notificationFails) throw new IllegalStateException();
        notifications++;
    }
}
