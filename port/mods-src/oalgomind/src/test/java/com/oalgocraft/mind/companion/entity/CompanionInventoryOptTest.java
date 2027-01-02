package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonObject;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * Comprehensive unit, conservation, scoring, invalidation, concurrency, and side-safety tests for
 * Wave 16 Track 6 ({@link CompanionInventory} &amp; {@link CompanionFakePlayerBridge}).
 * Runs cleanly without bootstrapping Minecraft registries.
 */
class CompanionInventoryOptTest {

    // -------------------------------------------------------------------------
    // 1. Strict server-side / zero client-import bytecode guard
    // -------------------------------------------------------------------------

    @Test
    void zeroClientOrFbxImportsInInventoryAndFakePlayerBridge() throws Exception {
        assertNoForbiddenBytecodeRefs(CompanionInventory.class);
        assertNoForbiddenBytecodeRefs(CompanionInventory.SlotLookupIndex.class);
        assertNoForbiddenBytecodeRefs(CompanionInventory.CompactResult.class);
        assertNoForbiddenBytecodeRefs(CompanionFakePlayerBridge.class);
        assertNoForbiddenBytecodeRefs(CompanionFakePlayerBridge.ActionResult.class);
    }

    private static void assertNoForbiddenBytecodeRefs(Class<?> clazz) throws Exception {
        String resource = clazz.getName().replace('.', '/') + ".class";
        List<String> violations = new ArrayList<>();
        try (InputStream in = clazz.getClassLoader().getResourceAsStream(resource)) {
            Assertions.assertNotNull(in, "Missing class resource: " + resource);
            ClassReader cr = new ClassReader(in);
            cr.accept(new ClassVisitor(Opcodes.ASM9) {
                private void check(String descriptorOrOwner, String where) {
                    if (descriptorOrOwner == null) {
                        return;
                    }
                    if (descriptorOrOwner.contains("net/minecraft/client/")
                            || descriptorOrOwner.contains("dev/fbxskins/")
                            || descriptorOrOwner.contains("com/mojang/blaze3d/")
                            || descriptorOrOwner.contains("org/lwjgl/")) {
                        violations.add(where + " -> " + descriptorOrOwner);
                    }
                }

                @Override
                public void visit(int v, int acc, String name, String sig, String superName, String[] ifaces) {
                    check(superName, "super");
                    if (ifaces != null) {
                        for (String iface : ifaces) {
                            check(iface, "interface");
                        }
                    }
                }

                @Override
                public FieldVisitor visitField(int acc, String name, String desc, String sig, Object val) {
                    check(desc, "field:" + name);
                    check(sig, "fieldSig:" + name);
                    return null;
                }

                @Override
                public MethodVisitor visitMethod(int acc, String name, String desc, String sig, String[] ex) {
                    check(desc, "method:" + name);
                    check(sig, "methodSig:" + name);
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitTypeInsn(int opcode, String type) {
                            check(type, "typeInsn:" + name);
                        }

                        @Override
                        public void visitFieldInsn(int opcode, String owner, String fname, String fdesc) {
                            check(owner, "fieldOwner:" + name);
                            check(fdesc, "fieldDesc:" + name);
                        }

                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mname, String mdesc, boolean itf) {
                            check(owner, "callOwner:" + name);
                            check(mdesc, "callDesc:" + name);
                        }
                    };
                }
            }, 0);
        }
        Assertions.assertTrue(violations.isEmpty(),
                "Forbidden client/fbx bytecode references in " + clazz.getSimpleName() + ": " + violations);
    }

    // -------------------------------------------------------------------------
    // 2. O(1) SlotLookupIndex: masks, slot 35 high-bit, invalidation, bounds, parity
    // -------------------------------------------------------------------------

    @Test
    void slotLookupIndexExactAndQueryMasksAndInvalidation() {
        CompanionInventory.SlotLookupIndex idx = new CompanionInventory.SlotLookupIndex();
        Assertions.assertTrue(idx.isDirty());
        Assertions.assertEquals(0, idx.usedSlotCount());
        Assertions.assertEquals(36, idx.emptySlotCount());
        Assertions.assertEquals(0, idx.firstEmptySlot());
        Assertions.assertEquals(-1, idx.bestFoodSlot());

        // Rebuild with items including high slot 35 (verifies 64-bit shift 1L << 35 without int overflow).
        idx.beginRebuild();
        idx.indexSlot(0, "minecraft:cobblestone", "Cobblestone");
        idx.indexSlot(2, "minecraft:cooked_beef", "Steak",
                CompanionInventory.computeFoodScore(8, 0.8F), -1);
        idx.indexSlot(5, "minecraft:apple", "Apple",
                CompanionInventory.computeFoodScore(4, 0.3F), -1);
        idx.indexSlot(12, "minecraft:diamond_chestplate", "Diamond Chestplate",
                0.0, CompanionInventory.armorIndexForSlot(EquipmentSlot.CHEST));
        idx.indexSlot(35, "minecraft:cobblestone", "Cobblestone");
        idx.finishRebuild();

        Assertions.assertFalse(idx.isDirty());
        Assertions.assertEquals(1L, idx.rebuildCount());
        Assertions.assertEquals(5, idx.usedSlotCount());
        Assertions.assertEquals(31, idx.emptySlotCount());
        Assertions.assertEquals(1, idx.firstEmptySlot());
        Assertions.assertEquals(2, idx.bestFoodSlot());
        Assertions.assertEquals((1L << 0) | (1L << 35), idx.getExactIdMask("minecraft:cobblestone"));
        Assertions.assertEquals(0, idx.findFirstExactIdSlot("minecraft:cobblestone"));
        Assertions.assertEquals((1L << 0) | (1L << 35), idx.getExactPathMask("cobblestone"));
        Assertions.assertEquals(1L << 12, idx.equippableArmorMask(
                CompanionInventory.armorIndexForSlot(EquipmentSlot.CHEST)));
        Assertions.assertEquals(0L, idx.equippableArmorMask(
                CompanionInventory.armorIndexForSlot(EquipmentSlot.HEAD)));

        // Query cache populates and matches display name and substrings.
        Assertions.assertEquals(1L << 2, idx.getMatchingMask("steak"));
        Assertions.assertEquals(2, idx.findFirstMatchingSlot("steak"));
        Assertions.assertEquals((1L << 0) | (1L << 35), idx.getMatchingMask("cobble"));
        Assertions.assertEquals(2, idx.queryCacheSize());

        // Query cache is strictly bounded so arbitrary dynamic queries cannot leak memory.
        for (int q = 0; q < 200; q++) {
            Assertions.assertEquals(0L, idx.getMatchingMask("unique_miss_query_" + q));
        }
        Assertions.assertTrue(idx.queryCacheSize() <= 128,
                "Query cache must stay bounded at <= 128 entries, got " + idx.queryCacheSize());

        // Invalidate on mutation -> revision increments, dirty becomes true, rebuild clears stale slots.
        long revBefore = idx.revision();
        idx.markDirty();
        Assertions.assertTrue(idx.isDirty());
        Assertions.assertEquals(revBefore + 1, idx.revision());

        idx.beginRebuild();
        idx.indexSlot(35, "mekanism:ingot_osmium", "Osmium Ingot");
        idx.finishRebuild();

        Assertions.assertFalse(idx.isDirty());
        Assertions.assertEquals(2L, idx.rebuildCount());
        Assertions.assertEquals(1, idx.usedSlotCount());
        Assertions.assertEquals(0, idx.firstEmptySlot());
        Assertions.assertEquals(0L, idx.getExactIdMask("minecraft:cobblestone"));
        Assertions.assertEquals(1L << 35, idx.getExactIdMask("mekanism:ingot_osmium"));
        Assertions.assertEquals(35, idx.findFirstExactIdSlot("mekanism:ingot_osmium"));
        Assertions.assertEquals("", idx.slotId(0));
        Assertions.assertEquals(-1, idx.bestFoodSlot());
        Assertions.assertEquals(0, idx.queryCacheSize());
    }

    @Test
    void slotLookupIndexMatchesQueryParityRandomized() {
        Random rng = new Random(0xC0FFEEL);
        String[] sampleIds = {
                "minecraft:oak_log", "minecraft:stripped_oak_log", "minecraft:stick",
                "minecraft:sticky_piston", "create:brass_casing", "mekanism:ingot_osmium",
                "latexcraft:latex_tree_log", "minecraft:diamond_pickaxe", "minecraft:cooked_beef",
                "xenoflux:basalt_machine_casing"
        };
        String[] sampleNames = {
                "Oak Log", "Stripped Oak Log", "Stick",
                "Sticky Piston", "Brass Casing", "Osmium Ingot",
                "Latex Tree Log", "Diamond Pickaxe", "Steak",
                "Basalt Machine Casing"
        };
        String[] queries = {
                "oak_log", "minecraft:oak_log", "log", "stick", "minecraft:stick",
                "piston", "osmium", "steak", "casing", "pickaxe", "nonexistent", "  BRASS  "
        };

        CompanionInventory.SlotLookupIndex idx = new CompanionInventory.SlotLookupIndex();
        for (int trial = 0; trial < 50; trial++) {
            String[] ids = new String[CompanionInventory.MAIN_SIZE];
            String[] names = new String[CompanionInventory.MAIN_SIZE];
            idx.beginRebuild();
            for (int slot = 0; slot < CompanionInventory.MAIN_SIZE; slot++) {
                if (rng.nextInt(3) == 0) {
                    ids[slot] = "";
                    names[slot] = "";
                } else {
                    int pick = rng.nextInt(sampleIds.length);
                    ids[slot] = sampleIds[pick];
                    names[slot] = sampleNames[pick];
                    idx.indexSlot(slot, ids[slot], names[slot]);
                }
            }
            idx.finishRebuild();

            for (String q : queries) {
                String normQ = CompanionInventory.normalizeQuery(q);
                long expectedMask = 0L;
                for (int slot = 0; slot < CompanionInventory.MAIN_SIZE; slot++) {
                    if (!ids[slot].isEmpty() && CompanionInventory.matchesQuery(ids[slot], names[slot], q)) {
                        expectedMask |= (1L << slot);
                    }
                }
                Assertions.assertEquals(expectedMask, idx.getMatchingMask(normQ),
                        "Parity mismatch on trial " + trial + " query=" + q);
                int expectedFirst = expectedMask == 0L ? -1 : Long.numberOfTrailingZeros(expectedMask);
                Assertions.assertEquals(expectedFirst, idx.findFirstMatchingSlot(normQ));
            }
        }
    }

    @Test
    void exactItemIdAndEnchantmentNormalizationHelpers() {
        Assertions.assertEquals("", CompanionInventory.normalizeExactItemId(null));
        Assertions.assertEquals("", CompanionInventory.normalizeExactItemId("   "));
        Assertions.assertEquals("minecraft:stick", CompanionInventory.normalizeExactItemId("  Stick "));
        Assertions.assertEquals("mekanism:ingot_osmium",
                CompanionInventory.normalizeExactItemId("Mekanism:Ingot_Osmium"));

        Assertions.assertEquals("", CompanionInventory.normalizeEnchantmentPath(null));
        Assertions.assertEquals("efficiency", CompanionInventory.normalizeEnchantmentPath("minecraft:efficiency"));
        Assertions.assertEquals("miners_fervor", CompanionInventory.normalizeEnchantmentPath("Apotheosis:Miners_Fervor"));
        Assertions.assertEquals("mending", CompanionInventory.normalizeEnchantmentPath("  MENDING "));
    }

    // -------------------------------------------------------------------------
    // 3. Smarter Enchanted + Modded Tool, Weapon, and Armor Scoring
    // -------------------------------------------------------------------------

    @Test
    void enchantedAndModdedToolScoringRanksCorrectly() {
        // Enchanted diamond pickaxe beats unenchanted netherite pickaxe on ore.
        double enchDiaBonus = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:efficiency", 4, "minecraft:fortune", 3, "minecraft:mending", 1),
                "minecraft:iron_ore", true);
        double enchDiaScore = CompanionInventory.computeToolScore(
                true, 8.0F, 0.7, enchDiaBonus, CompanionInventory.estimateModdedToolTierBonus("minecraft:diamond_pickaxe"));
        double plainNethScore = CompanionInventory.computeToolScore(
                true, 9.0F, 1.0, 0.0, CompanionInventory.estimateModdedToolTierBonus("minecraft:netherite_pickaxe"));
        Assertions.assertTrue(enchDiaScore > plainNethScore,
                "Eff IV + Fort III diamond pickaxe should beat plain netherite on iron_ore");

        // Silk Touch beats Fortune on delicate blocks (glass / ice / glowstone / sculk), while
        // Fortune beats Silk Touch on ores.
        double fortuneOnOre = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:fortune", 3), "mekanism:deepslate_osmium_ore", true);
        double silkOnOre = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:silk_touch", 1), "mekanism:deepslate_osmium_ore", true);
        Assertions.assertTrue(fortuneOnOre > silkOnOre);

        double fortuneOnGlass = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:fortune", 3), "minecraft:glass", true);
        double silkOnGlass = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:silk_touch", 1), "minecraft:glass", true);
        Assertions.assertTrue(silkOnGlass > fortuneOnGlass);

        // Wrong tool with heavy enchantments MUST NOT beat a correct tool on obsidian.
        double wrongGoldEnch = CompanionInventory.computeToolEnchantmentBonus(
                Map.of("minecraft:efficiency", 5, "minecraft:fortune", 3, "minecraft:unbreaking", 3),
                "minecraft:obsidian", false);
        double wrongGoldScore = CompanionInventory.computeToolScore(
                false, 12.0F, 1.0, wrongGoldEnch, CompanionInventory.estimateModdedToolTierBonus("minecraft:golden_pickaxe"));
        double correctDiaScore = CompanionInventory.computeToolScore(
                true, 8.0F, 1.0, 0.0, CompanionInventory.estimateModdedToolTierBonus("minecraft:diamond_pickaxe"));
        Assertions.assertTrue(correctDiaScore > wrongGoldScore,
                "Correct diamond pickaxe must beat wrong enchanted gold pickaxe on obsidian");

        // Modded Apotheosis Efficiency scales strictly monotonically past level 5.
        double eff5 = CompanionInventory.scoreToolEnchantment("minecraft:efficiency", 5, "minecraft:stone", true);
        double eff7 = CompanionInventory.scoreToolEnchantment("minecraft:efficiency", 7, "minecraft:stone", true);
        double eff10 = CompanionInventory.scoreToolEnchantment("minecraft:efficiency", 10, "minecraft:stone", true);
        Assertions.assertTrue(eff10 > eff7 && eff7 > eff5);

        // Modded omni-tools & block classification hints.
        Assertions.assertEquals("pickaxe", CompanionInventory.classifyBlockToolHint("minecraft:enchanting_table"));
        Assertions.assertEquals("pickaxe", CompanionInventory.classifyBlockToolHint("mekanism:steel_casing"));
        Assertions.assertEquals("axe", CompanionInventory.classifyBlockToolHint("storagedrawers:oak_full_drawers_4"));
        Assertions.assertEquals("hoe", CompanionInventory.classifyBlockToolHint("minecraft:hay_block"));
        Assertions.assertEquals("shears", CompanionInventory.classifyBlockToolHint("minecraft:cobweb"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("mekanism:meka_tool", "pickaxe"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("mekanism:meka_tool", "axe"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("mekanism:atomic_disassembler", "shovel"));
        Assertions.assertTrue(CompanionInventory.matchesToolHint("mod:allthemodium_paxel", "hoe"));
        Assertions.assertTrue(CompanionInventory.estimateModdedToolTierBonus("mekanism:meka_tool")
                > CompanionInventory.estimateModdedToolTierBonus("minecraft:netherite_pickaxe"));
        Assertions.assertTrue(CompanionInventory.estimateModdedToolTierBonus("minecraft:netherite_pickaxe")
                > CompanionInventory.estimateModdedToolTierBonus("minecraft:diamond_pickaxe"));
    }

    @Test
    void enchantedAndModdedWeaponAndArmorScoringRanksCorrectly() {
        // Enchanted diamond sword beats unenchanted netherite sword.
        double sharpFireBonus = CompanionInventory.computeWeaponEnchantmentBonus(
                Map.of("minecraft:sharpness", 5, "minecraft:fire_aspect", 2, "minecraft:mending", 1));
        double enchDiaSword = CompanionInventory.computeWeaponScore(7.0, 0.8, sharpFireBonus, 1.6, true);
        double plainNethSword = CompanionInventory.computeWeaponScore(8.0, 1.0, 0.0, 1.6, true);
        Assertions.assertTrue(enchDiaSword > plainNethSword);

        // Dedicated sword beats mining pickaxe of equal damage.
        double ironSword = CompanionInventory.computeWeaponScore(6.0, 1.0, 0.0, 1.6, true);
        double miningPick = CompanionInventory.computeWeaponScore(6.0, 1.0, 0.0, 1.2, false);
        Assertions.assertTrue(ironSword > miningPick);

        // Fast modded katana beats slower weapon of equal base damage.
        double fastKatana = CompanionInventory.computeWeaponScore(7.0, 1.0, 0.0, 2.4, true);
        double slowClaymore = CompanionInventory.computeWeaponScore(7.0, 1.0, 0.0, 1.0, true);
        Assertions.assertTrue(fastKatana > slowClaymore);

        // Armor: Protection IV + Mending Diamond Chestplate beats unenchanted Netherite Chestplate.
        double prot4Bonus = CompanionInventory.computeArmorEnchantmentBonus(
                Map.of("minecraft:protection", 4, "minecraft:unbreaking", 3, "minecraft:mending", 1),
                EquipmentSlot.CHEST);
        double enchDiaChest = CompanionInventory.computeArmorScore(8.0, 2.0, 0.0, 0.0, prot4Bonus, 0.8);
        double plainNethChest = CompanionInventory.computeArmorScore(8.0, 3.0, 0.1, 0.0, 0.0, 1.0);
        double enchNethChest = CompanionInventory.computeArmorScore(8.0, 3.0, 0.1, 0.0, prot4Bonus, 0.8);
        Assertions.assertTrue(enchDiaChest > plainNethChest,
                "Prot IV + Unb III + Mending diamond chest should beat plain netherite");
        Assertions.assertTrue(enchNethChest > enchDiaChest,
                "Same-enchant netherite should beat diamond due to toughness + knockback resistance");

        // Slot-specific armor enchantments rank higher on their native slot.
        Assertions.assertTrue(
                CompanionInventory.scoreArmorEnchantment("minecraft:feather_falling", 4, EquipmentSlot.FEET)
                        > CompanionInventory.scoreArmorEnchantment("minecraft:feather_falling", 4, EquipmentSlot.HEAD));
        Assertions.assertTrue(
                CompanionInventory.scoreArmorEnchantment("minecraft:respiration", 3, EquipmentSlot.HEAD)
                        > CompanionInventory.scoreArmorEnchantment("minecraft:respiration", 3, EquipmentSlot.FEET));

        // Modded tank chestplate with +MAX_HEALTH & +KNOCKBACK_RESISTANCE beats plain diamond.
        double tankModChest = CompanionInventory.computeArmorScore(6.0, 2.0, 0.25, 4.0, 0.0, 1.0);
        double plainDiaChest = CompanionInventory.computeArmorScore(8.0, 2.0, 0.0, 0.0, 0.0, 1.0);
        Assertions.assertTrue(tankModChest > plainDiaChest);

        // Curse of Binding disqualifies armor completely (score == 0.0).
        double cursedEnch = CompanionInventory.computeArmorEnchantmentBonus(
                Map.of("minecraft:protection", 4, "minecraft:binding_curse", 1), EquipmentSlot.HEAD);
        Assertions.assertEquals(Double.NEGATIVE_INFINITY, cursedEnch);
        Assertions.assertEquals(0.0, CompanionInventory.computeArmorScore(10.0, 4.0, 0.2, 4.0, cursedEnch, 1.0));

        // Modded energy armor fallback scores MekaSuit > Archmage Robes and rejects non-armor equippables.
        double mekaChest = CompanionInventory.estimateModdedArmorFallback("mekanism:mekasuit_bodyarmor", EquipmentSlot.CHEST);
        double mageRobe = CompanionInventory.estimateModdedArmorFallback("ars_nouveau:archmage_robes", EquipmentSlot.CHEST);
        Assertions.assertTrue(mekaChest > mageRobe && mageRobe > 0.0);
        Assertions.assertEquals(0.0, CompanionInventory.estimateModdedArmorFallback("minecraft:carved_pumpkin", EquipmentSlot.HEAD));
        Assertions.assertEquals(0.0, CompanionInventory.estimateModdedArmorFallback("minecraft:zombie_head", EquipmentSlot.HEAD));
        Assertions.assertEquals(0.0, CompanionInventory.estimateModdedArmorFallback("minecraft:elytra", EquipmentSlot.CHEST));
        Assertions.assertEquals(0.0, CompanionInventory.estimateModdedArmorFallback("create:goggles", EquipmentSlot.HEAD));
    }

    // -------------------------------------------------------------------------
    // 4. Fast Stack Compacting: conservation, preferredSlot, components, fuzz
    // -------------------------------------------------------------------------

    @Test
    void compactSlotArraysConservesItemsRespectsComponentsAndPreferredHotbar() {
        String[] keys = new String[10];
        int[] counts = new int[10];
        int[] maxes = new int[10];
        Arrays.fill(keys, "");

        // Slot 0: 20 plain cobble, Slot 3 (selected hotbar): 10 plain cobble, Slot 6: 50 plain cobble
        // Slot 4: 12 named cobble (different components!), Slot 8: 15 named cobble
        // Slot 5: 1 diamond sword (unstackable), Slot 7: 1 diamond sword (unstackable)
        // Slot 9: 80 overstacked stone (must NEVER be truncated!)
        keys[0] = "minecraft:cobblestone#plain"; counts[0] = 20; maxes[0] = 64;
        keys[3] = "minecraft:cobblestone#plain"; counts[3] = 10; maxes[3] = 64;
        keys[6] = "minecraft:cobblestone#plain"; counts[6] = 50; maxes[6] = 64;
        keys[4] = "minecraft:cobblestone#named"; counts[4] = 12; maxes[4] = 64;
        keys[8] = "minecraft:cobblestone#named"; counts[8] = 15; maxes[8] = 64;
        keys[5] = "minecraft:diamond_sword#plain"; counts[5] = 1; maxes[5] = 1;
        keys[7] = "minecraft:diamond_sword#plain"; counts[7] = 1; maxes[7] = 1;
        keys[9] = "minecraft:stone#plain"; counts[9] = 80; maxes[9] = 64;

        CompanionInventory.CompactResult res = CompanionInventory.compactSlotArrays(keys, counts, maxes, 3);
        Assertions.assertEquals(2, res.slotsFreed());
        Assertions.assertTrue(res.itemsMoved() > 0);

        // Preferred slot 3 is topped up to 64 (never drained!), slot 0 freed, slot 6 holds 16 (total 80).
        Assertions.assertEquals(64, counts[3]);
        Assertions.assertEquals(0, counts[0]);
        Assertions.assertEquals("", keys[0]);
        Assertions.assertEquals(16, counts[6]);

        // Named cobble stayed strictly separate from plain cobble: 12 + 15 = 27 in slot 4, slot 8 freed.
        Assertions.assertEquals(27, counts[4]);
        Assertions.assertEquals(0, counts[8]);

        // Unstackable swords untouched.
        Assertions.assertEquals(1, counts[5]);
        Assertions.assertEquals(1, counts[7]);

        // Overstacked slot untouched (zero item loss!).
        Assertions.assertEquals(80, counts[9]);

        // Idempotent second call.
        Assertions.assertEquals(CompanionInventory.CompactResult.NO_OP,
                CompanionInventory.compactSlotArrays(keys, counts, maxes, 3));
    }

    @Test
    void compactSlotArraysFuzzConservationZeroLossZeroDuplication() {
        Random rng = new Random(0x5A17BEEFL);
        String[] pool = {
                "minecraft:cobblestone#0", "minecraft:cobblestone#custom",
                "minecraft:oak_planks#0", "minecraft:ender_pearl#0",
                "minecraft:diamond_pickaxe#0", "mekanism:ingot_osmium#0",
                "create:andesite_alloy#0"
        };
        int[] poolMax = {64, 64, 64, 16, 1, 64, 64};

        for (int trial = 0; trial < 1000; trial++) {
            String[] keys = new String[CompanionInventory.MAIN_SIZE];
            int[] counts = new int[CompanionInventory.MAIN_SIZE];
            int[] maxes = new int[CompanionInventory.MAIN_SIZE];
            Map<String, Integer> totalsBefore = new HashMap<>();

            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                if (rng.nextInt(4) == 0) {
                    keys[i] = "";
                    counts[i] = 0;
                    maxes[i] = 64;
                } else {
                    int idx = rng.nextInt(pool.length);
                    keys[i] = pool[idx];
                    maxes[i] = poolMax[idx];
                    counts[i] = 1 + rng.nextInt(maxes[i]);
                    totalsBefore.merge(keys[i], counts[i], Integer::sum);
                }
            }
            int pref = rng.nextInt(CompanionInventory.HOTBAR_SIZE);
            CompanionInventory.compactSlotArrays(keys, counts, maxes, pref);

            Map<String, Integer> totalsAfter = new HashMap<>();
            Map<String, Integer> partialsByKey = new HashMap<>();
            for (int i = 0; i < CompanionInventory.MAIN_SIZE; i++) {
                if (counts[i] > 0) {
                    Assertions.assertFalse(keys[i].isEmpty(), "Non-zero count must retain key");
                    Assertions.assertTrue(counts[i] <= maxes[i], "Stack must never exceed maxStackSize");
                    totalsAfter.merge(keys[i], counts[i], Integer::sum);
                    if (maxes[i] > 1 && counts[i] < maxes[i]) {
                        partialsByKey.merge(keys[i], 1, Integer::sum);
                    }
                } else {
                    Assertions.assertEquals(0, counts[i]);
                }
            }

            // 1. Exact count conservation per unique item+component key (0 loss, 0 duplication).
            Assertions.assertEquals(totalsBefore, totalsAfter, "Conservation violated on trial " + trial);

            // 2. Optimal compaction: at most 1 partial stack per mergeable key.
            for (Map.Entry<String, Integer> e : partialsByKey.entrySet()) {
                Assertions.assertTrue(e.getValue() <= 1,
                        "Expected <=1 partial stack for " + e.getKey() + " on trial " + trial);
            }

            // 3. Strictly idempotent.
            Assertions.assertEquals(CompanionInventory.CompactResult.NO_OP,
                    CompanionInventory.compactSlotArrays(keys, counts, maxes, pref));
        }
    }

    // -------------------------------------------------------------------------
    // 5. CompanionFakePlayerBridge helpers
    // -------------------------------------------------------------------------

    @Test
    void fakePlayerBridgeSanitizeProfileNameParity() {
        Assertions.assertEquals("AI_OalgoAI", CompanionFakePlayerBridge.sanitizeProfileName(null));
        Assertions.assertEquals("AI_OalgoAI", CompanionFakePlayerBridge.sanitizeProfileName(""));
        Assertions.assertEquals("AI_OalgoAI", CompanionFakePlayerBridge.sanitizeProfileName("!!!---   "));
        Assertions.assertEquals("AI_Azy", CompanionFakePlayerBridge.sanitizeProfileName("Azy"));
        Assertions.assertEquals("AI_Azy_01", CompanionFakePlayerBridge.sanitizeProfileName("Azy_01!@#"));
        Assertions.assertEquals("AI_Azy01_", CompanionFakePlayerBridge.sanitizeProfileName("Azy 01!@#_"));
        Assertions.assertEquals("AI_VeryLongCompa",
                CompanionFakePlayerBridge.sanitizeProfileName("VeryLongCompanionName123"));
        Assertions.assertEquals(16,
                CompanionFakePlayerBridge.sanitizeProfileName("VeryLongCompanionName123").length());

        CompanionFakePlayerBridge bridge = new CompanionFakePlayerBridge(UUID.randomUUID(), "Azy");
        Assertions.assertEquals("AI_Azy", bridge.fakePlayerName());
        Assertions.assertEquals(bridge.fakePlayerUuid(), bridge.gameProfile().id());
    }

    // -------------------------------------------------------------------------
    // 6. CompanionInventory container invalidation, empty fast-paths & concurrency
    // -------------------------------------------------------------------------

    @Test
    void companionInventoryEmptyFastPathsInvalidationAndThreadSafety() throws Exception {
        CompanionInventory inv = new CompanionInventory();
        Assertions.assertTrue(inv.isEmpty());
        Assertions.assertEquals(0, inv.usedSlotCount());
        Assertions.assertEquals(0, inv.totalNonEmptySlotCount());
        Assertions.assertEquals(-1, inv.findFoodSlot());
        Assertions.assertEquals(-1, inv.findExactItem("minecraft:cobblestone"));
        Assertions.assertEquals(-1, inv.findItem("cobble"));
        Assertions.assertEquals(0, inv.countExactItem("minecraft:cobblestone"));
        Assertions.assertEquals(0, inv.countItem("cobble", true));
        Assertions.assertEquals(0L, inv.getMainSlotMaskForItemId("minecraft:cobblestone"));
        Assertions.assertEquals(CompanionInventory.CompactResult.NO_OP, inv.compactStacksDetailed());
        Assertions.assertEquals(0, inv.autoEquipBestArmor());
        Assertions.assertEquals(-1, inv.selectBestWeapon());
        Assertions.assertEquals(-1, inv.selectBestToolFor(null));
        Assertions.assertTrue(inv.canAddItem(ItemStack.EMPTY));
        Assertions.assertTrue(inv.addItem(ItemStack.EMPTY).isEmpty());
        Assertions.assertTrue(CompanionInventory.isExactStackMatch(ItemStack.EMPTY, ItemStack.EMPTY));
        Assertions.assertEquals(0, inv.syncToPlayerInventory(null));
        Assertions.assertEquals(0, inv.syncFromPlayerInventory(null));

        // setItem and direct SimpleContainer mutations both advance mutation epoch (invalidation).
        long e0 = inv.getMainMutationEpoch();
        inv.setItem(0, ItemStack.EMPTY);
        long e1 = inv.getMainMutationEpoch();
        Assertions.assertTrue(e1 > e0, "setItem must invalidate main index epoch");

        inv.getMainContainer().setItem(5, ItemStack.EMPTY);
        long e2 = inv.getMainMutationEpoch();
        Assertions.assertTrue(e2 > e1, "Direct SimpleContainer.setItem must invalidate main index epoch");

        inv.clear();
        long e3 = inv.getMainMutationEpoch();
        Assertions.assertTrue(e3 > e2, "clear() must invalidate main index epoch");

        // Summary JSON works cleanly on empty inventory via O(1) index.
        JsonObject summary = inv.toSummaryJson();
        Assertions.assertEquals(0, summary.get("usedSlots").getAsInt());
        Assertions.assertFalse(summary.get("hasFood").getAsBoolean());

        // Concurrent readers & mutators must never throw or deadlock.
        ExecutorService pool = Executors.newFixedThreadPool(4);
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(4);
        AtomicReference<Throwable> failure = new AtomicReference<>();
        try {
            for (int t = 0; t < 4; t++) {
                final int tid = t;
                pool.submit(() -> {
                    try {
                        start.await();
                        for (int i = 0; i < 500; i++) {
                            if ((tid & 1) == 0) {
                                inv.setItem(i % CompanionInventory.MAIN_SIZE, ItemStack.EMPTY);
                                inv.setSelectedHotbar(i % CompanionInventory.HOTBAR_SIZE);
                                inv.compactStacks();
                            } else {
                                inv.findExactItem("minecraft:cobblestone");
                                inv.countItem("cobble", true);
                                inv.usedSlotCount();
                                inv.findFoodSlot();
                                inv.toSummaryJson();
                            }
                        }
                    } catch (Throwable ex) {
                        failure.compareAndSet(null, ex);
                    } finally {
                        done.countDown();
                    }
                });
            }
            start.countDown();
            Assertions.assertTrue(done.await(15, TimeUnit.SECONDS), "Concurrent inventory stress timed out");
            Assertions.assertNull(failure.get(), () -> "Concurrent failure: " + failure.get());
        } finally {
            pool.shutdownNow();
        }
    }
}
