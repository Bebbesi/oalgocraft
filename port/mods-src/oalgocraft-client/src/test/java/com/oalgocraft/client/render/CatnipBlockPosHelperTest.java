package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import org.junit.jupiter.api.Test;

final class CatnipBlockPosHelperTest {
    @Test
    void decodesLegacyCompoundPosWithoutTouchingModernIntArrayOrMissing() {
        CompoundTag legacyPos = new CompoundTag();
        legacyPos.putInt("X", 2);
        legacyPos.putInt("Y", 0);
        legacyPos.putInt("Z", -3);
        CompoundTag parent = new CompoundTag();
        parent.put("Pos", legacyPos);

        assertEquals(new BlockPos(2, 0, -3), CatnipBlockPosHelper.tryReadLegacyCompoundPos(parent, "Pos"));

        // Modern int-array format returns null so Catnip proceeds through BlockPos.CODEC cleanly.
        CompoundTag modernParent = new CompoundTag();
        modernParent.putIntArray("Pos", new int[] {2, 0, -3});
        assertNull(CatnipBlockPosHelper.tryReadLegacyCompoundPos(modernParent, "Pos"));

        // Missing key or null inputs return null safely.
        assertNull(CatnipBlockPosHelper.tryReadLegacyCompoundPos(new CompoundTag(), "Pos"));
        assertNull(CatnipBlockPosHelper.tryReadLegacyCompoundPos(null, "Pos"));
        assertNull(CatnipBlockPosHelper.tryReadLegacyCompoundPos(parent, null));
    }

    @Test
    void mixinIsRegisteredClientOnlyAndGuardedByPlugin() throws Exception {
        try (var in = getClass().getClassLoader().getResourceAsStream("oalgocraft_client.mixins.json")) {
            assertNotNull(in, "oalgocraft_client.mixins.json must be on classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8))
                    .getAsJsonObject();
            JsonArray client = root.getAsJsonArray("client");
            assertNotNull(client);
            boolean found = false;
            for (var el : client) {
                if ("CatnipNbtBlockPosMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "CatnipNbtBlockPosMixin must be registered in client mixins");
        }
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.createmod.catnip.api.nbt.NBTHelper",
                "com.oalgocraft.client.mixin.CatnipNbtBlockPosMixin",
                cls -> false));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "net.createmod.catnip.api.nbt.NBTHelper",
                "com.oalgocraft.client.mixin.CatnipNbtBlockPosMixin",
                "net.createmod.catnip.api.nbt.NBTHelper"::equals));
    }
}
