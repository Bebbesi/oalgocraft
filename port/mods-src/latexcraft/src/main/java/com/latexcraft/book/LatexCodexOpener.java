package com.latexcraft.book;

/**
 * Dedicated-server-safe callback bridge allowing {@link LatexCodexItem} to open the client-only
 * Codex screen without referencing any client package or class from common code.
 */
public final class LatexCodexOpener {
    private static final Runnable NO_OP = () -> {};
    private static volatile Runnable clientOpener = NO_OP;

    private LatexCodexOpener() {}

    /** Registers the client-side opener handler during {@code Dist.CLIENT} initialization. */
    public static void registerClientHandler(Runnable handler) {
        clientOpener = handler != null ? handler : NO_OP;
    }

    /** Invokes the registered client opener, or does nothing safely on dedicated servers. */
    public static void open() {
        clientOpener.run();
    }

    /** Resets the opener back to a safe no-op (for unit tests). */
    public static void reset() {
        clientOpener = NO_OP;
    }
}
