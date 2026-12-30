package zeh.createlowheated;

/** The fire of a burner: how long it still burns and when the next piece of fuel is taken. No game classes in here. */
final class BurnerFuel {
    /** The next piece is taken this long before the fire goes out, so the heat never drops between two pieces. */
    static final int REFILL_AT = 20;

    private int remaining;

    int remaining() {
        return remaining;
    }

    void setRemaining(int ticks) {
        remaining = Math.max(0, ticks);
    }

    boolean isBurning() {
        return remaining > 0;
    }

    boolean wantsFuel() {
        return remaining <= REFILL_AT;
    }

    void add(int ticks) {
        remaining += Math.max(0, ticks);
    }

    void tick() {
        remaining = Math.max(0, remaining - 1);
    }
}
