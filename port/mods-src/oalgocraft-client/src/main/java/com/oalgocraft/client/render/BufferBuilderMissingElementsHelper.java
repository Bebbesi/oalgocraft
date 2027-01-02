package com.oalgocraft.client.render;

/**
 * Pure helper backing {@link com.oalgocraft.client.mixin.BufferBuilderMissingElementsMixin}.
 *
 * <p>Vanilla MC 26.4 {@code BufferBuilder.lambda$endLastVertex$0(int i)} checks
 * {@code (this.elementsToFill & i) != 0} instead of {@code (this.elementsToFill & (1 << i)) != 0},
 * causing missing vertex elements with bit index {@code >= 3} ({@code UV1}, {@code UV2},
 * {@code UV3}, {@code Normal}, {@code LineWidth}) to be omitted from
 * {@code "Missing elements in vertex: ..."} crash diagnostics.
 */
public final class BufferBuilderMissingElementsHelper {
    private BufferBuilderMissingElementsHelper() {}

    /**
     * Converts a semantic element index {@code i} ({@code 0..31}) into its bitmask {@code 1 << i},
     * returning {@code 0} for out-of-range indices to avoid Java shift wrap-around.
     */
    public static int elementBitMask(int elementIndex) {
        return (elementIndex >= 0 && elementIndex < 32) ? (1 << elementIndex) : 0;
    }

    public static boolean isElementMissing(int elementsToFill, int elementIndex) {
        return (elementsToFill & elementBitMask(elementIndex)) != 0;
    }
}
