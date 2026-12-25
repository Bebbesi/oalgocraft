package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

final class EndOfFramePostEffectGuardTest {
    private static final Identifier END_OF_FRAME = Identifier.withDefaultNamespace("end_of_frame");

    @Test
    void mapsPostEffectIdToJsonResourcePath() {
        assertEquals(
                Identifier.fromNamespaceAndPath("minecraft", "post_effect/end_of_frame.json"),
                EndOfFramePostEffectGuard.postEffectResourceId(END_OF_FRAME));
        assertEquals(
                Identifier.fromNamespaceAndPath("arphex", "post_effect/geckorenderer/sepia.json"),
                EndOfFramePostEffectGuard.postEffectResourceId(
                        Identifier.fromNamespaceAndPath("arphex", "geckorenderer/sepia")));
    }

    @Test
    void skipsEndOfFrameWhenResourceIsAbsent() {
        AtomicReference<Identifier> checked = new AtomicReference<>();
        assertTrue(EndOfFramePostEffectGuard.shouldSkipMissing(END_OF_FRAME, END_OF_FRAME, id -> {
            checked.set(id);
            return false;
        }));
        assertEquals(Identifier.fromNamespaceAndPath("minecraft", "post_effect/end_of_frame.json"), checked.get());
    }

    @Test
    void allowsEndOfFrameWhenResourceIsPresent() {
        assertFalse(EndOfFramePostEffectGuard.shouldSkipMissing(END_OF_FRAME, END_OF_FRAME, id -> true));
    }

    @Test
    void neverSkipsOtherPostEffectsOrNull() {
        Identifier creeper = Identifier.withDefaultNamespace("creeper");
        assertFalse(EndOfFramePostEffectGuard.shouldSkipMissing(creeper, END_OF_FRAME, id -> {
            throw new AssertionError("Should not probe resource manager for non-end_of_frame IDs");
        }));
        assertFalse(EndOfFramePostEffectGuard.shouldSkipMissing(null, END_OF_FRAME, id -> false));
        assertFalse(EndOfFramePostEffectGuard.shouldSkipMissing(END_OF_FRAME, null, id -> false));
    }
}
