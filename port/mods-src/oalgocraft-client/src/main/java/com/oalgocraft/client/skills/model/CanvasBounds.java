package com.oalgocraft.client.skills.model;

/**
 * Immutable world-space bounding box of the constellation canvas.
 */
public record CanvasBounds(int minX, int maxX, int minY, int maxY) {
    public static final CanvasBounds EMPTY = new CanvasBounds(0, 0, 0, 0);

    public CanvasBounds {
        if (maxX < minX) {
            int tmp = minX;
            minX = maxX;
            maxX = tmp;
        }
        if (maxY < minY) {
            int tmp = minY;
            minY = maxY;
            maxY = tmp;
        }
    }

    public int width() {
        return maxX - minX;
    }

    public int height() {
        return maxY - minY;
    }

    public double centerX() {
        return (minX + maxX) * 0.5;
    }

    public double centerY() {
        return (minY + maxY) * 0.5;
    }

    public boolean isEmpty() {
        return minX == 0 && maxX == 0 && minY == 0 && maxY == 0;
    }
}
