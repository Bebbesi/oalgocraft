package com.latexcraft;

import java.util.List;
import net.minecraft.core.particles.ParticleType;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.crafting.RecipeSerializer;
import net.minecraft.world.item.crafting.RecipeType;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.material.Fluid;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.attachment.AttachmentType;
import net.neoforged.neoforge.registries.DeferredRegister;
import net.neoforged.neoforge.registries.NeoForgeRegistries;

/**
 * Shared {@link DeferredRegister} instances for all LatexCraft modules.
 *
 * <p><strong>NeoForge 26.4 Fluid Note:</strong> NeoForge 26.4 removed {@code FluidType} and
 * {@code NeoForgeRegistries.FLUID_TYPES}. Register fluids directly via {@link #FLUIDS} using
 * {@code net.neoforged.neoforge.fluids.BaseFlowingFluid} + {@code Fluid.Properties}
 * ({@code FluidPropertiesExtension}) and client rendering via {@code IClientFluidExtensions} /
 * {@code RegisterFluidModelsEvent}.
 *
 * <p>Feature modules expose a public static {@code init()} method that registers entries into the
 * shared fields below. {@code lc-integrator-release} wires each feature module's {@code init()}
 * call into {@link #registerAll(IEventBus)} once all modules land.
 */
public final class ModRegistries {
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIds.MOD_ID);

    public static final DeferredRegister<Fluid> FLUIDS =
            DeferredRegister.create(Registries.FLUID, ModIds.MOD_ID);

    public static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, ModIds.MOD_ID);

    public static final DeferredRegister<MenuType<?>> MENUS =
            DeferredRegister.create(Registries.MENU, ModIds.MOD_ID);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final DeferredRegister.DataComponents DATA_COMPONENTS =
            DeferredRegister.createDataComponents(Registries.DATA_COMPONENT_TYPE, ModIds.MOD_ID);

    public static final DeferredRegister<RecipeType<?>> RECIPE_TYPES =
            DeferredRegister.create(Registries.RECIPE_TYPE, ModIds.MOD_ID);

    public static final DeferredRegister<RecipeSerializer<?>> RECIPE_SERIALIZERS =
            DeferredRegister.create(Registries.RECIPE_SERIALIZER, ModIds.MOD_ID);

    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, ModIds.MOD_ID);

    public static final DeferredRegister<CreativeModeTab> CREATIVE_TABS =
            DeferredRegister.create(Registries.CREATIVE_MODE_TAB, ModIds.MOD_ID);

    public static final DeferredRegister<ParticleType<?>> PARTICLE_TYPES =
            DeferredRegister.create(Registries.PARTICLE_TYPE, ModIds.MOD_ID);

    public static final DeferredRegister<AttachmentType<?>> ATTACHMENT_TYPES =
            DeferredRegister.create(NeoForgeRegistries.Keys.ATTACHMENT_TYPES, ModIds.MOD_ID);

    /** Dedicated v3/v1.0.61 DeferredRegisters so v1 {@link #ITEMS} remains strictly v1 while v3 content orders cleanly via {@code ModCreativeTabV2}. */
    private static final DeferredRegister.Blocks V3_BLOCKS =
            DeferredRegister.createBlocks(ModIds.MOD_ID);

    private static final DeferredRegister.Items V3_ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    private static final DeferredRegister.Entities V3_ENTITIES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final List<DeferredRegister<?>> ALL_REGISTERS = List.of(
            DATA_COMPONENTS,
            SOUNDS,
            FLUIDS,
            BLOCKS,
            ITEMS,
            BLOCK_ENTITIES,
            MENUS,
            ENTITY_TYPES,
            RECIPE_TYPES,
            RECIPE_SERIALIZERS,
            PARTICLE_TYPES,
            ATTACHMENT_TYPES,
            CREATIVE_TABS
    );

    private ModRegistries() {}

    /**
     * Triggers static initialization of scaffold and feature registries, then attaches every
     * {@link DeferredRegister} to the mod event bus.
     */
    public static void registerAll(IEventBus modEventBus) {
        // Core scaffold registries
        ModDataComponents.init();
        ModSounds.init();
        ModCreativeTab.init();

        // Wave-1 feature module init() hooks (wired by lc-integrator-release)
        com.latexcraft.fluid.FluidRegistry.init();
        com.latexcraft.machine.MachineRegistry.init();
        com.latexcraft.item.armor.WearableRegistry.init();
        com.latexcraft.item.weapon.WeaponRegistry.init();
        com.latexcraft.block.BlockRegistry.init();
        com.latexcraft.leash.LeashRegistry.init();

        // Wave-2 feature module init() hooks (wired by lc-integrator-release)
        com.latexcraft.item.dye.LatexDyeInit.init();
        com.latexcraft.combat.LatexCombatInit.init();

        for (DeferredRegister<?> register : ALL_REGISTERS) {
            register.register(modEventBus);
        }

        // Wave-5 / v2.0 feature modules with self-contained DeferredRegisters
        com.latexcraft.v2.ModSoundsV2.register(modEventBus);
        com.latexcraft.v2.effect.ModEffectsV2.register(modEventBus);
        com.latexcraft.v2.fluid.ModFluidsV2.register(modEventBus);
        com.latexcraft.v2.tank.ModTanksV2.register(modEventBus);
        com.latexcraft.v2.utility.ModUtilityV2.register(modEventBus);
        com.latexcraft.v2.prison.ModPrisonBlocksV2.register(modEventBus);
        com.latexcraft.v2.arch.ModArchExpansionV2.register(modEventBus);
        com.latexcraft.v2.dimension.ModDimensionV2.register(modEventBus);
        com.latexcraft.v2.vacbed.ModVacbedV2.register(modEventBus);
        com.latexcraft.v2.cross.ModCrossV2.register(modEventBus);
        com.latexcraft.v2.weapon.rope.ModRopeWeaponV2.register(modEventBus);
        com.latexcraft.v2.weapon.bolas.ModBolasWeaponV2.register(modEventBus);
        com.latexcraft.v2.tree.ModLatexTreeV2.register(modEventBus);
        com.latexcraft.v2.flora.ModFloraV2.register(modEventBus);
        com.latexcraft.v2.nature.ModNatureExpansionV2.register(modEventBus);
        com.latexcraft.v2.entity.goo.ModMobGooV2.register(modEventBus);
        com.latexcraft.v2.entity.drone.ModMobDroneV2.register(modEventBus);
        com.latexcraft.v2.entity.cultist.ModMobCultistV2.register(modEventBus);
        com.latexcraft.v2.entity.boss.ModBossLeviathanV2.register(modEventBus);
        // v1.0.56 Predators Pack A & Pack B (each register() attaches ENTITIES, ITEMS, attributes & spawn placements)
        com.latexcraft.v2.entity.prowler.ModMobProwlerV2.register(modEventBus);
        com.latexcraft.v2.entity.weaver.ModMobWeaverV2.register(modEventBus);
        com.latexcraft.v2.entity.swooper.ModMobSwooperV2.register(modEventBus);
        com.latexcraft.v2.entity.juggernaut.ModMobJuggernautV2.register(modEventBus);
        com.latexcraft.v2.entity.sentinel.ModMobSentinelV2.register(modEventBus);
        com.latexcraft.v2.entity.hound.ModMobHoundV2.register(modEventBus);
        // Track E (V3) 15 aquatic/cave/tentacle species, 4 bosses, 4 boss trophies & 15 spawn eggs
        com.latexcraft.v2.mob.v3.ModEntitiesV3.register(modEventBus);
        // Wave v1.0.61 Track G & H: 5 Boss Trophy Pedestals, 4 Signature Boss Weapons, 16 Gothic/Lab 3D Decor & 8 Aquatic Flora
        com.latexcraft.v2.relic.ModRelicPedestalsV3.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicWhipV3.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicFangV3.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicLanceV3.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicGlaiveV3.register(V3_ITEMS);
        com.latexcraft.v2.decor.ModGothicDecorV3.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.decor.ModLabFurnitureV3.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.nature.ModAquaticFloraV3.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.62 Track K & L: 6 Living Wildlife, 4 Boss Charms, Exploration Tools, Interactive Decor/Seat & 8 Flora/Geology
        com.latexcraft.v2.mob.v4.ModEntitiesV4.register(modEventBus);
        com.latexcraft.v2.relic.ModBossCharmsV4.register(V3_ITEMS);
        com.latexcraft.v2.utility.ModExplorationToolsV4.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.decor.ModInteractiveDecorV4.register(V3_BLOCKS, V3_ITEMS, V3_ENTITIES);
        com.latexcraft.v2.nature.ModFloraGeologyV4.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.63 Apex Sovereigns: 2 Apex Bosses, 4 Predators, Summon Altar + 6 Catalysts, 2 Trophies + 2 Pedestals, Sovereign Armor, 6 Elixirs, 10 Grand Arch Blocks
        com.latexcraft.v2.mob.v5.ModEntitiesV5.register(modEventBus);
        com.latexcraft.v2.relic.ModBossAltarsV5.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.relic.ModBossTrophiesV5.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.relic.ModSovereignArmorV5.register(V3_ITEMS);
        com.latexcraft.v2.alchemy.ModLatexAlchemyV5.register(V3_ITEMS);
        com.latexcraft.v2.decor.ModGrandArchV5.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.64 The Centennial Sovereign: Boss 7 & 8 + 4 V6 Creatures, 2 Boss Weapons, 2 Boss Charms, 5 Sovereign Tools, 2 Trophies/Pedestals/Catalysts, 12 Nature & 8 Interactive Decor
        com.latexcraft.v2.mob.v6.ModEntitiesV6.register(modEventBus);
        com.latexcraft.v2.relic.ModRelicScepterV6.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicHammerV6.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModBossCharmsV6.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModSovereignToolsV6.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModBossTrophiesV6.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.nature.ModNatureV6.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.decor.ModInteractiveDecorV6.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.65 The Primordial Pantheon & Living Realm: 6 V7 Creatures, 2 Boss Weapons (8/8), 2 Boss Charms (8/8), 4 Music Discs, 12 Arch Pieces, 4 Functional Machines & 4 Exotic Tree Blocks
        com.latexcraft.v2.mob.v7.ModEntitiesV7.register(modEventBus);
        com.latexcraft.v2.relic.ModRelicTridentV7.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModRelicStaffV7.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModBossCharmsV7.register(V3_ITEMS);
        com.latexcraft.v2.relic.ModMusicDiscsV7.register(V3_ITEMS);
        com.latexcraft.v2.decor.ModArchFamilyV7.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.decor.ModMachinesV7.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.nature.ModTreesV7.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.66 The Grand Sovereign Apotheosis: Boss 9 & 10, 2 Mounts + Summon Tools, 4 V8 Creatures, Pantheon V8 Arsenal (10/10), 2 Music Discs (6/6), 10 Decor Blocks & 8 Nature/Flora Blocks
        com.latexcraft.v2.mob.v8.ModEntitiesV8.register(modEventBus);
        com.latexcraft.v2.relic.ModRelicPantheonV8.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.relic.ModMusicDiscsV8.register(V3_ITEMS);
        com.latexcraft.v2.decor.ModDecorV8.register(V3_BLOCKS, V3_ITEMS);
        com.latexcraft.v2.nature.ModNatureV8.register(V3_BLOCKS, V3_ITEMS);
        // Wave v1.0.67 The Eternal Sovereign Masterpiece: 4 Deep-Cavern & Citadel Creatures (61 Living Species) + 10 Grand Decorative, Lighting & Display Blocks
        com.latexcraft.v2.mob.v9.ModEntitiesV9.register(modEventBus);
        com.latexcraft.v2.decor.ModGrandDecorV9.register(V3_BLOCKS, V3_ITEMS);
        V3_BLOCKS.register(modEventBus);
        V3_ITEMS.register(modEventBus);
        V3_ENTITIES.register(modEventBus);
        com.latexcraft.book.ModBookV2.register(modEventBus);
        // ModCreativeTabV2 is intentionally not registered: all 78 v2.0/v1.0.56 items/blocks are unified
        // into ModCreativeTab.MAIN_TAB ("LatexCraft"), avoiding an empty Expansion tab WARN in JEI.
    }
}
