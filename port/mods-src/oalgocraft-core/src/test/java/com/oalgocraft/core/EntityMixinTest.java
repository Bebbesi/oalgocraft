package com.oalgocraft.core;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.Marker;
import net.neoforged.neoforge.attachment.AttachmentType;
import org.junit.jupiter.api.Test;
import sun.misc.Unsafe;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class EntityMixinTest {
    private static Unsafe unsafe() throws Exception {
        Field f = Unsafe.class.getDeclaredField("theUnsafe");
        f.setAccessible(true);
        return (Unsafe) f.get(null);
    }

    private static Entity allocateUnassigned(Unsafe unsafe) throws Exception {
        return (Entity) unsafe.allocateInstance(Marker.class);
    }

    @Test
    void mixinConfigRegistersEntityMixinAndTargetsMatchMc26_4() throws Exception {
        try (InputStream in = EntityMixinTest.class.getClassLoader().getResourceAsStream("oalgocraft.mixins.json")) {
            assertNotNull(in, "oalgocraft.mixins.json missing from classpath");
            JsonObject root = JsonParser.parseReader(new InputStreamReader(in, StandardCharsets.UTF_8)).getAsJsonObject();
            JsonArray mixins = root.getAsJsonArray("mixins");
            boolean found = false;
            for (JsonElement el : mixins) {
                if ("EntityMixin".equals(el.getAsString())) {
                    found = true;
                    break;
                }
            }
            assertTrue(found, "EntityMixin must be listed under mixins in oalgocraft.mixins.json");
        }

        Field idField = Entity.class.getDeclaredField("id");
        assertSame(int.class, idField.getType());
        assertEquals(0, Entity.INVALID_ENTITY_ID);
        Method eq = Entity.class.getDeclaredMethod("equals", Object.class);
        assertSame(boolean.class, eq.getReturnType());
        Method hc = Entity.class.getDeclaredMethod("hashCode");
        assertSame(int.class, hc.getReturnType());
    }

    @Test
    void equalsAndHashCodeContractHoldsForUnassignedAndAssignedIds() throws Exception {
        Unsafe u = unsafe();
        Entity a = allocateUnassigned(u);
        Entity b = allocateUnassigned(u);
        Entity c1 = allocateUnassigned(u);
        Entity c2 = allocateUnassigned(u);
        Entity c3 = allocateUnassigned(u);
        Entity d = allocateUnassigned(u);
        c1.setId(42);
        c2.setId(42);
        c3.setId(42);
        d.setId(99);

        // Sanity: raw getId() still rejects unassigned id == 0.
        assertThrows(IllegalStateException.class, a::getId);

        // Reflexivity & null/type safety.
        assertTrue(a.equals(a));
        assertTrue(c1.equals(c1));
        assertFalse(a.equals(null));
        assertFalse(a.equals("not-an-entity"));
        assertFalse(c1.equals(null));
        assertFalse(c1.equals(42));

        // Symmetry with id == 0 (distinct unassigned entities are never equal).
        assertFalse(a.equals(b));
        assertFalse(b.equals(a));
        assertFalse(a.equals(c1));
        assertFalse(c1.equals(a));

        // Symmetry & transitivity with assigned IDs.
        assertTrue(c1.equals(c2));
        assertTrue(c2.equals(c1));
        assertTrue(c2.equals(c3));
        assertTrue(c1.equals(c3));
        assertFalse(c1.equals(d));
        assertFalse(d.equals(c1));

        // hashCode contract: identity hash for id == 0, entity ID for assigned IDs.
        assertEquals(System.identityHashCode(a), a.hashCode());
        assertEquals(System.identityHashCode(b), b.hashCode());
        assertEquals(42, c1.hashCode());
        assertEquals(c1.hashCode(), c2.hashCode());
        assertEquals(99, d.hashCode());

        // Collection operations (mirrors ClientLevel.dragonParts.removeAll).
        List<Entity> parts = new ArrayList<>(List.of(a, c1, b));
        assertTrue(parts.removeAll(List.of(a)));
        assertEquals(2, parts.size());
        assertSame(c1, parts.get(0));
        assertSame(b, parts.get(1));

        Set<Entity> set = new HashSet<>(List.of(a, b, c1, d));
        assertEquals(4, set.size());
        assertTrue(set.contains(a));
        assertTrue(set.contains(b));
        assertTrue(set.contains(c2));
        assertTrue(set.contains(d));
    }

    @Test
    void syncDataSkipsRemovedEntityAndForwardsLiveEntity() throws Exception {
        Method syncData = Entity.class.getDeclaredMethod("syncData", AttachmentType.class);
        assertSame(void.class, syncData.getReturnType());

        Unsafe u = unsafe();
        Entity live = allocateUnassigned(u);
        Entity removed = allocateUnassigned(u);
        Field removalReason = Entity.class.getDeclaredField("removalReason");
        removalReason.setAccessible(true);
        removalReason.set(removed, Entity.RemovalReason.KILLED);

        assertFalse(live.isRemoved());
        assertTrue(removed.isRemoved());

        // Removed entity: cancelled at HEAD before AttachmentSync.syncEntityUpdate dereferences type.
        assertDoesNotThrow(() -> removed.syncData((AttachmentType<?>) null));
        // Live entity (even with health == 0 before removal): forwarded to AttachmentSync.syncEntityUpdate.
        assertThrows(NullPointerException.class, () -> live.syncData((AttachmentType<?>) null));
    }
}
