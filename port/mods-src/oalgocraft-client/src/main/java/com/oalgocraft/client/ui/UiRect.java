package com.oalgocraft.client.ui;

/**
 * Immutable axis-aligned integer rectangle in GUI scaled pixel coordinates.
 */
public record UiRect(int x, int y, int width, int height) {
    public int right() {
        return this.x + this.width;
    }

    public int bottom() {
        return this.y + this.height;
    }

    public int centerX() {
        return this.x + this.width / 2;
    }

    public int centerY() {
        return this.y + this.height / 2;
    }

    public boolean isEmpty() {
        return this.width <= 0 || this.height <= 0;
    }

    public UiRect movedTo(int newX, int newY) {
        return new UiRect(newX, newY, this.width, this.height);
    }

    public UiRect expanded(int pad) {
        return new UiRect(this.x - pad, this.y - pad, this.width + pad * 2, this.height + pad * 2);
    }

    public boolean intersects(UiRect other) {
        if (this.isEmpty() || other.isEmpty()) {
            return false;
        }
        return this.x < other.right()
                && this.right() > other.x
                && this.y < other.bottom()
                && this.bottom() > other.y;
    }

    public boolean intersectsWithPadding(UiRect other, int pad) {
        if (this.isEmpty() || other.isEmpty()) {
            return false;
        }
        if (pad <= 0) {
            return this.intersects(other);
        }
        return this.x < other.right() + pad
                && this.right() > other.x - pad
                && this.y < other.bottom() + pad
                && this.bottom() > other.y - pad;
    }

    public boolean contains(double px, double py) {
        return !this.isEmpty()
                && px >= this.x
                && py >= this.y
                && px < this.right()
                && py < this.bottom();
    }

    public boolean isWithin(int minX, int minY, int maxX, int maxY) {
        return this.x >= minX
                && this.y >= minY
                && this.right() <= maxX
                && this.bottom() <= maxY;
    }

    public long distanceSquaredTo(int targetX, int targetY) {
        long dx = (long) this.x - targetX;
        long dy = (long) this.y - targetY;
        return dx * dx + dy * dy;
    }
}
