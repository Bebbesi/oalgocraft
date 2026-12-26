package com.oalgocraft.core.compat;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.core.compat.CuriosCompat.PlaceResult;
import com.oalgocraft.core.compat.GravestoneCuriosData.SlotHint;
import com.oalgocraft.core.compat.GravestoneCuriosSupport.ItemDescriptor;
import com.oalgocraft.core.compat.GravestoneCuriosSupport.PlaceOutcome;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

final class GravestoneCuriosSupportTest {
    private record FakeStack(String id, int count, String tag) {
    }

    @Test
    void filtersKeptAndDestroyedItemsOutOfSnapshot() {
        List<SlotHint> snapshot = List.of(
                new SlotHint("ring", 0, false, "artifacts:lucky_scarf", 1),
                new SlotHint("ring", 1, false, "artifacts:lucky_scarf", 1),
                new SlotHint("back", 0, false, "sophisticatedbackpacks:backpack", 1),
                new SlotHint("charm", 0, false, "soulbound:kept_charm", 1));
        List<ItemDescriptor> additional = List.of(
                new ItemDescriptor("artifacts:lucky_scarf", 1),
                new ItemDescriptor("sophisticatedbackpacks:backpack", 1));

        List<SlotHint> matched = GravestoneCuriosSupport.matchSnapshotToAdditional(snapshot, additional);
        assertEquals(2, matched.size());
        assertEquals("ring", matched.get(0).slotId());
        assertEquals(0, matched.get(0).slotIndex());
        assertEquals("back", matched.get(1).slotId());
        assertEquals(0, matched.get(1).slotIndex());
    }

    @Test
    void restoresExactActiveCosmeticAndDuplicateSlots() {
        List<FakeStack> graveAdditional = List.of(
                new FakeStack("mod:ring", 1, "r0"),
                new FakeStack("mod:ring", 1, "r1"),
                new FakeStack("mod:hat", 1, "cos"),
                new FakeStack("minecraft:cobblestone", 64, "junk"));
        List<SlotHint> hints = List.of(
                new SlotHint("ring", 0, false, "mod:ring", 1),
                new SlotHint("ring", 1, false, "mod:ring", 1),
                new SlotHint("head", 0, true, "mod:hat", 1));

        Map<String, FakeStack> equipped = new LinkedHashMap<>();
        List<FakeStack> remaining = GravestoneCuriosSupport.restoreGeneric(
                graveAdditional,
                hints,
                FakeStack::id,
                FakeStack::count,
                (hint, stack) -> {
                    String key = hint.slotId() + ":" + hint.slotIndex() + ":" + hint.cosmetic();
                    equipped.put(key, stack);
                    return new PlaceOutcome<>(PlaceResult.PLACED, null);
                },
                stack -> false);

        assertEquals("r0", equipped.get("ring:0:false").tag());
        assertEquals("r1", equipped.get("ring:1:false").tag());
        assertEquals("cos", equipped.get("head:0:true").tag());
        assertEquals(1, remaining.size());
        assertEquals("minecraft:cobblestone", remaining.get(0).id());
    }

    @Test
    void swapsOccupiedSlotAndPreservesDisplacedItemWithoutDuplication() {
        List<FakeStack> graveAdditional = List.of(new FakeStack("mod:backpack", 1, "grave_bp"));
        List<SlotHint> hints = List.of(new SlotHint("back", 0, false, "mod:backpack", 1));
        FakeStack tempEquipped = new FakeStack("mod:temp_cape", 1, "temp");

        Map<String, FakeStack> equipped = new LinkedHashMap<>();
        equipped.put("back:0:false", tempEquipped);

        List<FakeStack> remaining = GravestoneCuriosSupport.restoreGeneric(
                graveAdditional,
                hints,
                FakeStack::id,
                FakeStack::count,
                (hint, stack) -> {
                    String key = hint.slotId() + ":" + hint.slotIndex() + ":" + hint.cosmetic();
                    FakeStack prev = equipped.put(key, stack);
                    return new PlaceOutcome<>(PlaceResult.SWAPPED, prev);
                },
                stack -> false);

        assertEquals("grave_bp", equipped.get("back:0:false").tag());
        assertEquals(1, remaining.size());
        assertEquals("temp", remaining.get(0).tag());
    }

    @Test
    void fallsBackToFirstEmptySlotWhenExactSlotLockedOrLegacyGrave() {
        List<FakeStack> graveAdditional = List.of(
                new FakeStack("mod:ring", 1, "r"),
                new FakeStack("minecraft:diamond", 3, "d"));

        List<FakeStack> autoEquipped = new ArrayList<>();
        List<FakeStack> remaining = GravestoneCuriosSupport.restoreGeneric(
                graveAdditional,
                List.of(new SlotHint("ring", 0, false, "mod:ring", 1)),
                FakeStack::id,
                FakeStack::count,
                (hint, stack) -> new PlaceOutcome<>(PlaceResult.SKIPPED, null),
                stack -> {
                    if ("mod:ring".equals(stack.id())) {
                        autoEquipped.add(stack);
                        return true;
                    }
                    return false;
                });

        assertEquals(1, autoEquipped.size());
        assertEquals("r", autoEquipped.get(0).tag());
        assertEquals(1, remaining.size());
        assertEquals("minecraft:diamond", remaining.get(0).id());
        assertTrue(autoEquipped.stream().noneMatch(s -> "minecraft:diamond".equals(s.id())));
    }
}
