package com.oalgocraft.client.nametag;

import java.lang.ref.WeakReference;
import java.util.function.ToIntFunction;
import net.minecraft.client.gui.Font;
import net.minecraft.network.chat.Component;

/**
 * Lock-free, torn-read-free direct-mapped weak cache for rendered nametag text widths.
 *
 * <p>Each slot holds a single immutable {@link Entry} extending {@link WeakReference}, avoiding
 * parallel key/value array tearing and full-cache flushes when switching {@link Font} instances.
 */
public final class NameTagWidthCache {
    private static final int MASK = 127;
    private static final Entry[] SLOTS = new Entry[MASK + 1];

    private static final class Entry extends WeakReference<Component> {
        final Object font;
        final int width;

        Entry(Component key, Object font, int width) {
            super(key);
            this.font = font;
            this.width = width;
        }
    }

    private NameTagWidthCache() {}

    public static int getWidth(Font font, Component text) {
        if (font == null || text == null) {
            return 0;
        }
        return getWidth(font, text, font::width);
    }

    static int getWidth(Object font, Component text, ToIntFunction<Component> measurer) {
        if (font == null || text == null || measurer == null) {
            return 0;
        }
        int slot = System.identityHashCode(text) & MASK;
        Entry entry = SLOTS[slot];
        if (entry != null && entry.font == font && entry.get() == text) {
            return entry.width;
        }
        int width = measurer.applyAsInt(text);
        SLOTS[slot] = new Entry(text, font, width);
        return width;
    }

    static int slotCount() {
        return SLOTS.length;
    }
}
