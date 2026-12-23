package android.graphics;

/** Minimal fake: the unit tests run on a plain JVM without the Android framework. */
public final class Bitmap {
    public enum Config { ARGB_8888, HARDWARE }

    private final Config config;

    public Bitmap(Config config) {
        this.config = config;
    }

    public Config getConfig() {
        return config;
    }

    public Bitmap copy(Config target, boolean isMutable) {
        return new Bitmap(target);
    }
}
