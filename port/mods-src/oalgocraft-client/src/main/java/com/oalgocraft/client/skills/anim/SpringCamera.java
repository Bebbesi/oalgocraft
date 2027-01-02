package com.oalgocraft.client.skills.anim;

/**
 * Pure-Java 2D camera with critically-damped spring panning, log-space zooming,
 * cursor-anchored zoom, drag inertia, and astrolabe margin clamping.
 *
 * <p>Zero Minecraft, OpenGL, or GLFW dependencies. All time steps are clamped to
 * {@link #MAX_DT} so GC pauses or alt-tabbing never teleport the view.
 */
public final class SpringCamera {
    public static final double DEFAULT_MIN_ZOOM = 0.35;
    public static final double DEFAULT_MAX_ZOOM = 2.6;
    public static final double DEFAULT_ZOOM = 0.65;
    public static final double MAX_DT = 0.05;

    public static final double DEFAULT_WORLD_MIN_X = -480.0;
    public static final double DEFAULT_WORLD_MAX_X = 476.0;
    public static final double DEFAULT_WORLD_MIN_Y = -473.0;
    public static final double DEFAULT_WORLD_MAX_Y = 470.0;
    public static final double DEFAULT_MARGIN = 160.0;

    public static final double DEFAULT_PAN_OMEGA = 14.0;
    public static final double DEFAULT_ZOOM_OMEGA = 16.0;
    public static final double DEFAULT_SCROLL_LOG_STEP = 0.16551443847757333; // ln(1.18)

    private static final double REDUCED_MOTION_PAN_OMEGA = 32.0;
    private static final double REDUCED_MOTION_ZOOM_OMEGA = 36.0;
    private static final double MAX_INERTIA_SPEED = 2200.0;
    private static final double INERTIA_TIME = 0.16;
    private static final double POS_EPSILON = 1e-4;
    private static final double ZOOM_EPSILON = 1e-5;

    /** Immutable 2D world/screen coordinate pair. */
    public record Point2D(double x, double y) {}

    private double x;
    private double y;
    private double targetX;
    private double targetY;
    private double vx;
    private double vy;

    private double logZoom;
    private double targetLogZoom;
    private double logZoomVelocity;

    private double minZoom = DEFAULT_MIN_ZOOM;
    private double maxZoom = DEFAULT_MAX_ZOOM;
    private double minLogZoom = Math.log(DEFAULT_MIN_ZOOM);
    private double maxLogZoom = Math.log(DEFAULT_MAX_ZOOM);

    private double minBoundX = DEFAULT_WORLD_MIN_X - DEFAULT_MARGIN;
    private double maxBoundX = DEFAULT_WORLD_MAX_X + DEFAULT_MARGIN;
    private double minBoundY = DEFAULT_WORLD_MIN_Y - DEFAULT_MARGIN;
    private double maxBoundY = DEFAULT_WORLD_MAX_Y + DEFAULT_MARGIN;

    private double panOmega = DEFAULT_PAN_OMEGA;
    private double zoomOmega = DEFAULT_ZOOM_OMEGA;
    private boolean reducedMotion;

    private boolean zoomAnchorActive;
    private double anchorWorldX;
    private double anchorWorldY;
    private double anchorScreenX;
    private double anchorScreenY;
    private int anchorViewportW;
    private int anchorViewportH;

    private boolean dragging;
    private double dragVelX;
    private double dragVelY;

    public SpringCamera() {
        this(0.0, 0.0, DEFAULT_ZOOM);
    }

    public SpringCamera(double initialX, double initialY, double initialZoom) {
        double safeX = Double.isFinite(initialX) ? initialX : 0.0;
        double safeY = Double.isFinite(initialY) ? initialY : 0.0;
        double safeZoom = Double.isFinite(initialZoom) && initialZoom > 0.0 ? initialZoom : DEFAULT_ZOOM;
        double clampedZoom = clamp(safeZoom, minZoom, maxZoom);
        this.x = clampX(safeX);
        this.y = clampY(safeY);
        this.targetX = this.x;
        this.targetY = this.y;
        this.logZoom = Math.log(clampedZoom);
        this.targetLogZoom = this.logZoom;
    }

    /** Advances camera pan and log-space zoom springs by {@code dt} seconds (clamped to {@link #MAX_DT}). */
    public void step(double dt) {
        if (!Double.isFinite(dt) || dt <= 0.0) {
            return;
        }
        double clampedDt = Math.min(dt, MAX_DT);
        double wp = reducedMotion ? Math.max(panOmega, REDUCED_MOTION_PAN_OMEGA) : panOmega;
        double wz = reducedMotion ? Math.max(zoomOmega, REDUCED_MOTION_ZOOM_OMEGA) : zoomOmega;

        // Critically-damped spring on logZoom (analytical closed-form integration).
        double dz = logZoom - targetLogZoom;
        double ez = Math.exp(-wz * clampedDt);
        double cz = logZoomVelocity + wz * dz;
        logZoom = targetLogZoom + ez * (dz + cz * clampedDt);
        logZoomVelocity = ez * (logZoomVelocity - wz * cz * clampedDt);

        if (logZoom < minLogZoom) {
            logZoom = minLogZoom;
            logZoomVelocity = 0.0;
        } else if (logZoom > maxLogZoom) {
            logZoom = maxLogZoom;
            logZoomVelocity = 0.0;
        }
        if (Math.abs(logZoom - targetLogZoom) < ZOOM_EPSILON && Math.abs(logZoomVelocity) < ZOOM_EPSILON) {
            logZoom = targetLogZoom;
            logZoomVelocity = 0.0;
        }

        double currentZoom = Math.exp(logZoom);

        if (zoomAnchorActive && anchorViewportW > 0 && anchorViewportH > 0) {
            // Keep the anchored world point locked under the cursor on every intermediate frame.
            x = clampX(anchorWorldX - (anchorScreenX - anchorViewportW * 0.5) / currentZoom);
            y = clampY(anchorWorldY - (anchorScreenY - anchorViewportH * 0.5) / currentZoom);
            vx = 0.0;
            vy = 0.0;
            if (logZoom == targetLogZoom && logZoomVelocity == 0.0) {
                zoomAnchorActive = false;
            }
        } else if (!dragging) {
            // Critically-damped spring on world (x, y).
            double ep = Math.exp(-wp * clampedDt);

            double dx = x - targetX;
            double cx = vx + wp * dx;
            x = targetX + ep * (dx + cx * clampedDt);
            vx = ep * (vx - wp * cx * clampedDt);

            double dy = y - targetY;
            double cy = vy + wp * dy;
            y = targetY + ep * (dy + cy * clampedDt);
            vy = ep * (vy - wp * cy * clampedDt);

            if (x < minBoundX) {
                x = minBoundX;
                vx = 0.0;
            } else if (x > maxBoundX) {
                x = maxBoundX;
                vx = 0.0;
            }
            if (y < minBoundY) {
                y = minBoundY;
                vy = 0.0;
            } else if (y > maxBoundY) {
                y = maxBoundY;
                vy = 0.0;
            }

            if (Math.abs(x - targetX) < POS_EPSILON && Math.abs(vx) < POS_EPSILON) {
                x = targetX;
                vx = 0.0;
            }
            if (Math.abs(y - targetY) < POS_EPSILON && Math.abs(vy) < POS_EPSILON) {
                y = targetY;
                vy = 0.0;
            }
        } else {
            // Holding the mouse still during a drag bleeds off flick velocity cleanly.
            double dragDecay = Math.exp(-12.0 * clampedDt);
            dragVelX *= dragDecay;
            dragVelY *= dragDecay;
        }
    }

    /** Alias for {@link #step(double)}. */
    public void update(double dt) {
        step(dt);
    }

    /**
     * Smoothly zooms in log-space while pinning the world point under {@code (screenX, screenY)}.
     *
     * @param screenX   cursor X in viewport pixels
     * @param screenY   cursor Y in viewport pixels
     * @param delta     scroll notches ({@code > 0} zooms in, {@code < 0} zooms out)
     * @param viewportW viewport width in pixels
     * @param viewportH viewport height in pixels
     */
    public void zoomAt(double screenX, double screenY, double delta, int viewportW, int viewportH) {
        if (!Double.isFinite(screenX) || !Double.isFinite(screenY) || !Double.isFinite(delta)
                || delta == 0.0 || viewportW <= 0 || viewportH <= 0) {
            return;
        }
        double newTargetLogZoom = clamp(targetLogZoom + delta * DEFAULT_SCROLL_LOG_STEP, minLogZoom, maxLogZoom);
        if (Math.abs(newTargetLogZoom - targetLogZoom) < 1e-9 && Math.abs(logZoom - targetLogZoom) < 1e-7) {
            return;
        }

        double wx = screenToWorldX(screenX, viewportW);
        double wy = screenToWorldY(screenY, viewportH);
        double newTargetZoom = Math.exp(newTargetLogZoom);

        targetLogZoom = newTargetLogZoom;
        targetX = clampX(wx - (screenX - viewportW * 0.5) / newTargetZoom);
        targetY = clampY(wy - (screenY - viewportH * 0.5) / newTargetZoom);

        zoomAnchorActive = true;
        anchorWorldX = wx;
        anchorWorldY = wy;
        anchorScreenX = screenX;
        anchorScreenY = screenY;
        anchorViewportW = viewportW;
        anchorViewportH = viewportH;

        dragging = false;
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Zooms in/out around the center of the viewport. */
    public void zoomBy(double delta, int viewportW, int viewportH) {
        zoomAt(viewportW * 0.5, viewportH * 0.5, delta, viewportW, viewportH);
    }

    /** Smoothly transitions camera target to world point {@code (wx, wy)} and {@code targetZoom}. */
    public void focusWorld(double wx, double wy, double targetZoom) {
        if (Double.isFinite(wx)) {
            targetX = clampX(wx);
        }
        if (Double.isFinite(wy)) {
            targetY = clampY(wy);
        }
        if (Double.isFinite(targetZoom) && targetZoom > 0.0) {
            targetLogZoom = Math.log(clamp(targetZoom, minZoom, maxZoom));
        }
        zoomAnchorActive = false;
        dragging = false;
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Smoothly pans to world point {@code (wx, wy)} while keeping the current target zoom. */
    public void focusWorld(double wx, double wy) {
        if (Double.isFinite(wx)) {
            targetX = clampX(wx);
        }
        if (Double.isFinite(wy)) {
            targetY = clampY(wy);
        }
        zoomAnchorActive = false;
        dragging = false;
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Sets the target zoom clamped to {@code [minZoom, maxZoom]} without altering pan target. */
    public void setTargetZoom(double targetZoom) {
        if (!Double.isFinite(targetZoom) || targetZoom <= 0.0) {
            return;
        }
        targetLogZoom = Math.log(clamp(targetZoom, minZoom, maxZoom));
        zoomAnchorActive = false;
    }

    /**
     * Smoothly centers and zooms to fit the given world bounding box inside the viewport
     * with {@code padding} pixels on each side.
     */
    public void fitBounds(double minX, double minY, double maxX, double maxY,
                          int viewportW, int viewportH, double padding) {
        if (!Double.isFinite(minX) || !Double.isFinite(minY) || !Double.isFinite(maxX) || !Double.isFinite(maxY)
                || viewportW <= 0 || viewportH <= 0) {
            return;
        }
        double loX = Math.min(minX, maxX);
        double hiX = Math.max(minX, maxX);
        double loY = Math.min(minY, maxY);
        double hiY = Math.max(minY, maxY);
        double pad = Double.isFinite(padding) ? Math.max(0.0, padding) : 0.0;

        double usableW = Math.max(1.0, viewportW - 2.0 * pad);
        double usableH = Math.max(1.0, viewportH - 2.0 * pad);
        double spanW = Math.max(1.0, hiX - loX);
        double spanH = Math.max(1.0, hiY - loY);
        double fitZoom = clamp(Math.min(usableW / spanW, usableH / spanH), minZoom, maxZoom);

        focusWorld((loX + hiX) * 0.5, (loY + hiY) * 0.5, fitZoom);
    }

    /** Immediately snaps position and zoom to their current targets with zero velocity. */
    public void snapToTarget() {
        x = targetX;
        y = targetY;
        vx = 0.0;
        vy = 0.0;
        logZoom = targetLogZoom;
        logZoomVelocity = 0.0;
        zoomAnchorActive = false;
        dragging = false;
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Begins an interactive canvas drag gesture, arresting prior spring momentum. */
    public void beginDrag() {
        zoomAnchorActive = false;
        dragging = true;
        targetX = x;
        targetY = y;
        vx = 0.0;
        vy = 0.0;
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Pans directly by a screen-space mouse drag delta while tracking inertia velocity. */
    public void dragByScreen(double dxScreen, double dyScreen, double dt) {
        if (!Double.isFinite(dxScreen) || !Double.isFinite(dyScreen)) {
            return;
        }
        zoomAnchorActive = false;
        dragging = true;
        double z = getZoom();
        double worldDx = -dxScreen / z;
        double worldDy = -dyScreen / z;

        double nextX = clampX(x + worldDx);
        double nextY = clampY(y + worldDy);
        double actualDx = nextX - x;
        double actualDy = nextY - y;

        x = nextX;
        y = nextY;
        targetX = nextX;
        targetY = nextY;
        vx = 0.0;
        vy = 0.0;

        double effDt = (Double.isFinite(dt) && dt > 1e-4) ? Math.min(dt, MAX_DT) : (1.0 / 60.0);
        double instVx = actualDx / effDt;
        double instVy = actualDy / effDt;
        dragVelX = dragVelX * 0.45 + instVx * 0.55;
        dragVelY = dragVelY * 0.45 + instVy * 0.55;
    }

    /** Convenience drag overload assuming a nominal 60 Hz frame step. */
    public void dragByScreen(double dxScreen, double dyScreen) {
        dragByScreen(dxScreen, dyScreen, 1.0 / 60.0);
    }

    /** Releases an active drag gesture, transferring bounded smooth inertia unless reduced motion is active. */
    public void endDrag() {
        if (!dragging) {
            return;
        }
        dragging = false;
        if (!reducedMotion) {
            double speed = Math.hypot(dragVelX, dragVelY);
            double svx = dragVelX;
            double svy = dragVelY;
            if (speed > MAX_INERTIA_SPEED) {
                double scale = MAX_INERTIA_SPEED / speed;
                svx *= scale;
                svy *= scale;
            }
            targetX = clampX(x + svx * INERTIA_TIME);
            targetY = clampY(y + svy * INERTIA_TIME);
            vx = svx * 0.5;
            vy = svy * 0.5;
        }
        dragVelX = 0.0;
        dragVelY = 0.0;
    }

    /** Nudges the camera target by a world-space offset. */
    public void panWorld(double dxWorld, double dyWorld) {
        if (!Double.isFinite(dxWorld) || !Double.isFinite(dyWorld)) {
            return;
        }
        zoomAnchorActive = false;
        targetX = clampX(targetX + dxWorld);
        targetY = clampY(targetY + dyWorld);
    }

    /** Configures world clamping bounds with a comfortable astrolabe margin on every side. */
    public void setWorldBounds(double minX, double minY, double maxX, double maxY, double margin) {
        if (!Double.isFinite(minX) || !Double.isFinite(minY)
                || !Double.isFinite(maxX) || !Double.isFinite(maxY)) {
            return;
        }
        double pad = Double.isFinite(margin) ? Math.max(0.0, margin) : 0.0;
        double loX = Math.min(minX, maxX);
        double hiX = Math.max(minX, maxX);
        double loY = Math.min(minY, maxY);
        double hiY = Math.max(minY, maxY);
        this.minBoundX = loX - pad;
        this.maxBoundX = hiX + pad;
        this.minBoundY = loY - pad;
        this.maxBoundY = hiY + pad;

        this.x = clampX(this.x);
        this.y = clampY(this.y);
        this.targetX = clampX(this.targetX);
        this.targetY = clampY(this.targetY);
    }

    /** Configures zoom limits (both must be positive; automatically ordered). */
    public void setZoomLimits(double minZoom, double maxZoom) {
        if (!Double.isFinite(minZoom) || !Double.isFinite(maxZoom) || minZoom <= 0.0 || maxZoom <= 0.0) {
            return;
        }
        double lo = Math.max(0.05, Math.min(minZoom, maxZoom));
        double hi = Math.max(lo, Math.max(minZoom, maxZoom));
        this.minZoom = lo;
        this.maxZoom = hi;
        this.minLogZoom = Math.log(lo);
        this.maxLogZoom = Math.log(hi);
        this.logZoom = clamp(this.logZoom, this.minLogZoom, this.maxLogZoom);
        this.targetLogZoom = clamp(this.targetLogZoom, this.minLogZoom, this.maxLogZoom);
    }

    /** Sets pan and zoom spring angular frequencies (rad/s). */
    public void setSpringFrequencies(double panOmega, double zoomOmega) {
        if (Double.isFinite(panOmega) && panOmega > 0.1) {
            this.panOmega = panOmega;
        }
        if (Double.isFinite(zoomOmega) && zoomOmega > 0.1) {
            this.zoomOmega = zoomOmega;
        }
    }

    public void setReducedMotion(boolean reducedMotion) {
        this.reducedMotion = reducedMotion;
        if (reducedMotion) {
            dragVelX = 0.0;
            dragVelY = 0.0;
        }
    }

    public boolean isReducedMotion() {
        return reducedMotion;
    }

    // ---- Coordinate Transforms (zero-allocation primitives + Point2D records) ----

    public double worldToScreenX(double wx, int viewportW) {
        return viewportW * 0.5 + (wx - x) * Math.exp(logZoom);
    }

    public double worldToScreenY(double wy, int viewportH) {
        return viewportH * 0.5 + (wy - y) * Math.exp(logZoom);
    }

    public double screenToWorldX(double sx, int viewportW) {
        return x + (sx - viewportW * 0.5) / Math.exp(logZoom);
    }

    public double screenToWorldY(double sy, int viewportH) {
        return y + (sy - viewportH * 0.5) / Math.exp(logZoom);
    }

    public Point2D worldToScreen(double wx, double wy, int viewportW, int viewportH) {
        double z = Math.exp(logZoom);
        return new Point2D(viewportW * 0.5 + (wx - x) * z, viewportH * 0.5 + (wy - y) * z);
    }

    public Point2D screenToWorld(double sx, double sy, int viewportW, int viewportH) {
        double z = Math.exp(logZoom);
        return new Point2D(x + (sx - viewportW * 0.5) / z, y + (sy - viewportH * 0.5) / z);
    }

    /** Returns true if a world-space square centered at {@code (wx, wy)} overlaps the viewport. */
    public boolean isWorldRectVisible(double wx, double wy, double halfExtentWorld, int viewportW, int viewportH) {
        if (viewportW <= 0 || viewportH <= 0) {
            return false;
        }
        double z = Math.exp(logZoom);
        double sx = viewportW * 0.5 + (wx - x) * z;
        double sy = viewportH * 0.5 + (wy - y) * z;
        double r = Math.max(0.0, halfExtentWorld) * z;
        return sx + r >= 0.0 && sx - r <= viewportW && sy + r >= 0.0 && sy - r <= viewportH;
    }

    // ---- State Accessors ----

    public double getX() {
        return x;
    }

    public double getY() {
        return y;
    }

    public double getTargetX() {
        return targetX;
    }

    public double getTargetY() {
        return targetY;
    }

    public double getVelocityX() {
        return vx;
    }

    public double getVelocityY() {
        return vy;
    }

    public double getZoom() {
        return Math.exp(logZoom);
    }

    public double getTargetZoom() {
        return Math.exp(targetLogZoom);
    }

    public double getMinZoom() {
        return minZoom;
    }

    public double getMaxZoom() {
        return maxZoom;
    }

    public double getMinBoundX() {
        return minBoundX;
    }

    public double getMaxBoundX() {
        return maxBoundX;
    }

    public double getMinBoundY() {
        return minBoundY;
    }

    public double getMaxBoundY() {
        return maxBoundY;
    }

    public boolean isDragging() {
        return dragging;
    }

    public boolean isSettled() {
        return !dragging
                && !zoomAnchorActive
                && Math.abs(x - targetX) < POS_EPSILON
                && Math.abs(y - targetY) < POS_EPSILON
                && Math.abs(vx) < POS_EPSILON
                && Math.abs(vy) < POS_EPSILON
                && Math.abs(logZoom - targetLogZoom) < ZOOM_EPSILON
                && Math.abs(logZoomVelocity) < ZOOM_EPSILON;
    }

    private double clampX(double value) {
        return clamp(value, minBoundX, maxBoundX);
    }

    private double clampY(double value) {
        return clamp(value, minBoundY, maxBoundY);
    }

    private static double clamp(double value, double lo, double hi) {
        if (!Double.isFinite(value)) {
            return lo;
        }
        return value < lo ? lo : (value > hi ? hi : value);
    }
}
