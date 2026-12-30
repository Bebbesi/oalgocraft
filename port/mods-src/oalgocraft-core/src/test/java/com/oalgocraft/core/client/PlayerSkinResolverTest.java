package com.oalgocraft.core.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.common.collect.ImmutableMultimap;
import com.mojang.authlib.GameProfile;
import com.mojang.authlib.properties.Property;
import com.mojang.authlib.properties.PropertyMap;
import java.util.UUID;
import net.minecraft.resources.Identifier;
import org.junit.jupiter.api.Test;

final class PlayerSkinResolverTest {
    @Test
    void normalizeNameHandlesNullBlankTooLongAndCase() {
        assertNull(PlayerSkinResolver.normalizeName(null));
        assertNull(PlayerSkinResolver.normalizeName(""));
        assertNull(PlayerSkinResolver.normalizeName("   "));
        assertNull(PlayerSkinResolver.normalizeName("ThisUsernameIsWayTooLong"));
        assertEquals("neko_senpai_", PlayerSkinResolver.normalizeName("  NEKO_SENPAI_ "));
        assertEquals("bebbesii", PlayerSkinResolver.normalizeName("Bebbesii"));
    }

    @Test
    void shouldApplyTextureOnlyWhenCandidateNonNullAndChanged() {
        Identifier first = Identifier.fromNamespaceAndPath("minecraft", "textures/entity/player/wide/steve.png");
        Identifier firstCopy = Identifier.fromNamespaceAndPath("minecraft", "textures/entity/player/wide/steve.png");
        Identifier second = Identifier.fromNamespaceAndPath("minecraft", "skins/abc123");

        assertFalse(PlayerSkinResolver.shouldApplyTexture(null, null));
        assertFalse(PlayerSkinResolver.shouldApplyTexture(first, null));
        assertTrue(PlayerSkinResolver.shouldApplyTexture(null, first));
        assertFalse(PlayerSkinResolver.shouldApplyTexture(first, firstCopy));
        assertTrue(PlayerSkinResolver.shouldApplyTexture(first, second));
    }

    @Test
    void hasTexturesDetectsEmptyAndPopulatedPropertyMaps() {
        UUID id = UUID.nameUUIDFromBytes("OfflinePlayer:NEKO_SENPAI_".getBytes());
        GameProfile empty = new GameProfile(id, "NEKO_SENPAI_");
        assertFalse(PlayerSkinResolver.hasTextures(null));
        assertFalse(PlayerSkinResolver.hasTextures(empty));

        PropertyMap props = new PropertyMap(
                ImmutableMultimap.of("textures", new Property("textures", "eyJ0ZXh0dXJlcyI6e319")));
        GameProfile withTextures = new GameProfile(id, "NEKO_SENPAI_", props);
        assertTrue(PlayerSkinResolver.hasTextures(withTextures));
    }

    @Test
    void claimFaceIconTextureNeverCallsKeyHashCodeOrEquals() {
        final class HostileIcon {
            @Override
            public int hashCode() {
                throw new StackOverflowError("Icon.hashCode() must never be invoked");
            }

            @Override
            public boolean equals(Object other) {
                throw new AssertionError("Icon.equals() must never be invoked");
            }

            @Override
            public String toString() {
                throw new AssertionError("Icon.toString() must never be invoked");
            }
        }

        HostileIcon iconA = new HostileIcon();
        HostileIcon iconB = new HostileIcon();
        Identifier tex1 = Identifier.fromNamespaceAndPath("minecraft", "skins/alpha");
        Identifier tex1Copy = Identifier.fromNamespaceAndPath("minecraft", "skins/alpha");
        Identifier tex2 = Identifier.fromNamespaceAndPath("minecraft", "skins/beta");

        assertFalse(PlayerSkinResolver.claimFaceIconTexture(null, tex1));
        assertFalse(PlayerSkinResolver.claimFaceIconTexture(iconA, null));

        assertTrue(PlayerSkinResolver.claimFaceIconTexture(iconA, tex1));
        assertFalse(PlayerSkinResolver.claimFaceIconTexture(iconA, tex1Copy));
        assertTrue(PlayerSkinResolver.claimFaceIconTexture(iconA, tex2));
        assertFalse(PlayerSkinResolver.claimFaceIconTexture(iconA, tex2));

        // Distinct instance tracks its own applied texture by reference identity.
        assertTrue(PlayerSkinResolver.claimFaceIconTexture(iconB, tex1));
        assertFalse(PlayerSkinResolver.claimFaceIconTexture(iconB, tex1Copy));

        // clearSession() releases cached face-icon mappings cleanly on disconnect.
        PlayerSkinResolver.clearSession();
        assertTrue(PlayerSkinResolver.claimFaceIconTexture(iconA, tex2));
    }
}
