package com.oalgocraft.client.render;

import java.nio.ByteBuffer;

/**
 * Pure helper backing {@link com.oalgocraft.client.mixin.NativeImageClosedGuardMixin}.
 *
 * <p>Provides a thread-safe zero-capacity direct {@link ByteBuffer} view so callers of
 * {@code NativeImage.getPixelBytes()} on an already-closed image receive an empty direct buffer
 * instead of passing address {@code 0L} to {@code MemoryUtil.memByteBuffer}.
 */
public final class NativeImageClosedGuardHelper {
    private static final ByteBuffer EMPTY_DIRECT_BUFFER = ByteBuffer.allocateDirect(0);

    private NativeImageClosedGuardHelper() {}

    /**
     * Returns a fresh zero-capacity direct {@link ByteBuffer} view with independent position/limit
     * state, avoiding native allocation per call while remaining safe across concurrent threads.
     */
    public static ByteBuffer emptyPixelBytes() {
        return EMPTY_DIRECT_BUFFER.duplicate();
    }

    public static boolean isUnallocatedPointer(long pixels) {
        return pixels == 0L;
    }
}
