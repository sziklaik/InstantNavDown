package android.content;
import android.app.ActivityManager;
public class Context {
    public static final String ACTIVITY_SERVICE = "activity";
    public ActivityManager am = new ActivityManager();
    public Object getSystemService(String key) { return am; }
}
