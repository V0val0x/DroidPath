package android.view;

/** Recording fake: the unit tests run on a plain JVM without the Android framework. */
public final class MotionEvent {
    public static final int TOOL_TYPE_FINGER = 1;

    public static final class PointerProperties {
        public int id;
        public int toolType;
    }

    public static final class PointerCoords {
        public float x;
        public float y;
        public float pressure;
        public float size;
    }

    public PointerProperties[] properties;
    public PointerCoords[] coords;
    public int action;
    public int source;

    public static MotionEvent obtain(
            long downTime, long eventTime, int action, int pointerCount,
            PointerProperties[] properties, PointerCoords[] coords,
            int metaState, int buttonState, float xPrecision, float yPrecision,
            int deviceId, int edgeFlags, int source, int flags) {
        MotionEvent event = new MotionEvent();
        event.properties = properties;
        event.coords = coords;
        event.action = action;
        event.source = source;
        return event;
    }
}
