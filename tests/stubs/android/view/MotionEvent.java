package android.view;
public class MotionEvent {
    public static final int ACTION_DOWN = 0, ACTION_UP = 1, ACTION_MOVE = 2, ACTION_CANCEL = 3;
    private final int action;
    private final long down;
    public MotionEvent(int action, long down) { this.action = action; this.down = down; }
    public int getActionMasked() { return action; }
    public long getDownTime() { return down; }
}
