package com.oalgocraft.client.render;

import java.lang.ref.WeakReference;
import net.minecraft.client.renderer.texture.TextureAtlas;
import net.minecraft.client.renderer.texture.TextureAtlasSprite;
import net.minecraft.resources.Identifier;

/**
 * Atomic, reload-safe single-sprite cache keyed by the atlas's live {@code missingSprite()} identity.
 *
 * <p>MC 26.4 reuses the same {@link TextureAtlas} instance across {@code F3+T} reloads and replaces
 * {@code missingSprite} inside {@code TextureAtlas.upload()}. Comparing against a weak reference to
 * that sentinel invalidates immediately on reload without leaking the previous atlas or sprites.
 */
public final class AtlasSpriteCache {
    private record Entry(WeakReference<Object> generationRef, TextureAtlasSprite sprite) {}

    private final Identifier spriteId;
    private volatile Entry cached;

    public AtlasSpriteCache(Identifier spriteId) {
        this.spriteId = spriteId;
    }

    public TextureAtlasSprite get(TextureAtlas atlas) {
        if (atlas == null) {
            return null;
        }
        TextureAtlasSprite liveMissing = atlas.missingSprite();
        Entry entry = this.cached;
        if (entry != null && entry.generationRef.get() == liveMissing) {
            return entry.sprite;
        }
        TextureAtlasSprite sprite = atlas.getSprite(this.spriteId);
        this.cached = new Entry(new WeakReference<>(liveMissing), sprite);
        return sprite;
    }

    /** Pure helper for unit tests verifying reload-generation invalidation without booting MC. */
    static final class GenerationSlot<T> {
        private record SlotEntry<T>(WeakReference<Object> generationRef, T value) {}

        private volatile SlotEntry<T> entry;

        T get(Object liveGeneration, java.util.function.Supplier<T> loader) {
            SlotEntry<T> cur = this.entry;
            if (cur != null && cur.generationRef.get() == liveGeneration) {
                return cur.value;
            }
            T loaded = loader.get();
            this.entry = new SlotEntry<>(new WeakReference<>(liveGeneration), loaded);
            return loaded;
        }
    }
}
