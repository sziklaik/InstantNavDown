package android.os;
public class Handler {
    public Runnable removed;
    public void removeCallbacks(Runnable r) { removed = r; }
}
