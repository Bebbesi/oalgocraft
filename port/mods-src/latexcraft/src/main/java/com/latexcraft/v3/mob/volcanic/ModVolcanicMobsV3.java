package com.latexcraft.v3.mob.volcanic;

import java.util.List;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.component.DataComponents;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.item.component.CookingFuel;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.loot.providers.number.floats.ResolvableFloat;
import net.minecraft.world.level.storage.loot.providers.number.ints.ResolvableInt;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * LatexCraft V3 Wave 2 common/server registry for all 4 Volcanic &amp; Emissive-Spire Biome
 * Creatures (all fire &amp; Molten Black Latex immune), their 4 spawn eggs, and the Molten Cinder
 * Dust drop item.
 *
 * <ol>
 *   <li>{@code latexcraft:v3_molten_latex_strider} — Long-legged obsidian lake-walker (neutral, 26 HP)</li>
 *   <li>{@code latexcraft:v3_obsidian_spire_golem} — Towering jagged obsidian sentinel (68 HP, heavy slam)</li>
 *   <li>{@code latexcraft:v3_volcanic_magma_slime} — Bouncing molten-veined pitch-black slime (24 HP)</li>
 *   <li>{@code latexcraft:v3_cinder_ember_wisp} — Floating volcanic spark-latex sprite (16 HP)</li>
 * </ol>
 *
 * <p>Wired automatically via {@code tools/v3_fragments/lc2_mob_volcanic.json} into
 * {@code ModV3Bootstrap}. Strictly dedicated-server safe (zero client references).
 */
public final class ModVolcanicMobsV3 {

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(VolcanicMobsIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(VolcanicMobsIds.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<MoltenLatexStriderEntity>>
            V3_MOLTEN_LATEX_STRIDER = ENTITIES.registerEntityType(
                    VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER,
                    MoltenLatexStriderEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(0.95F, 2.05F)
                            .eyeHeight(1.72F)
                            .fireImmune()
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ObsidianSpireGolemEntity>>
            V3_OBSIDIAN_SPIRE_GOLEM = ENTITIES.registerEntityType(
                    VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM,
                    ObsidianSpireGolemEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.40F, 2.75F)
                            .eyeHeight(2.30F)
                            .fireImmune()
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<VolcanicMagmaSlimeEntity>>
            V3_VOLCANIC_MAGMA_SLIME = ENTITIES.registerEntityType(
                    VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME,
                    VolcanicMagmaSlimeEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.05F, 1.00F)
                            .eyeHeight(0.58F)
                            .fireImmune()
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CinderEmberWispEntity>>
            V3_CINDER_EMBER_WISP = ENTITIES.registerEntityType(
                    VolcanicMobsIds.V3_CINDER_EMBER_WISP,
                    CinderEmberWispEntity::new,
                    MobCategory.AMBIENT,
                    builder -> builder
                            .sized(0.55F, 0.72F)
                            .eyeHeight(0.42F)
                            .fireImmune()
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredItem<MoltenCinderDustItem> V3_CINDER_EMBER_WISP_DUST =
            ITEMS.registerItem(
                    VolcanicMobsIds.V3_CINDER_EMBER_WISP_DUST,
                    MoltenCinderDustItem::new,
                    props -> props
                            .fireResistant()
                            .rarity(Rarity.UNCOMMON)
                            .component(
                                    DataComponents.COOKING_FUEL,
                                    new CookingFuel(
                                            new ResolvableInt.Constant(MoltenCinderDustItem.BURN_TIME_TICKS),
                                            new ResolvableFloat.Constant(MoltenCinderDustItem.COOK_SPEED_MULTIPLIER)
                                    )
                            )
            );

    public static final DeferredItem<SpawnEggItem> V3_MOLTEN_LATEX_STRIDER_SPAWN_EGG =
            registerSpawnEgg(VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER_SPAWN_EGG, V3_MOLTEN_LATEX_STRIDER);

    public static final DeferredItem<SpawnEggItem> V3_OBSIDIAN_SPIRE_GOLEM_SPAWN_EGG =
            registerSpawnEgg(VolcanicMobsIds.V3_OBSIDIAN_SPIRE_GOLEM_SPAWN_EGG, V3_OBSIDIAN_SPIRE_GOLEM);

    public static final DeferredItem<SpawnEggItem> V3_VOLCANIC_MAGMA_SLIME_SPAWN_EGG =
            registerSpawnEgg(VolcanicMobsIds.V3_VOLCANIC_MAGMA_SLIME_SPAWN_EGG, V3_VOLCANIC_MAGMA_SLIME);

    public static final DeferredItem<SpawnEggItem> V3_CINDER_EMBER_WISP_SPAWN_EGG =
            registerSpawnEgg(VolcanicMobsIds.V3_CINDER_EMBER_WISP_SPAWN_EGG, V3_CINDER_EMBER_WISP);

    public static final List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> ALL_ENTITIES = List.of(
            V3_MOLTEN_LATEX_STRIDER,
            V3_OBSIDIAN_SPIRE_GOLEM,
            V3_VOLCANIC_MAGMA_SLIME,
            V3_CINDER_EMBER_WISP
    );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModVolcanicMobsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String itemId,
            DeferredHolder<EntityType<?>, EntityType<T>> entityHolder
    ) {
        return ITEMS.registerItem(
                itemId,
                SpawnEggItem::new,
                props -> props.spawns(entityHolder.get()).fireResistant()
        );
    }

    /** Idempotently attaches all volcanic entity/item registers and mod-bus listeners. */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (!REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModVolcanicMobsV3::registerAttributes);
        modEventBus.addListener(ModVolcanicMobsV3::registerSpawnPlacements);
    }

    /** Mod-bus listener binding default attributes for all 4 volcanic creatures. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(V3_MOLTEN_LATEX_STRIDER.get(), MoltenLatexStriderEntity.createAttributes().build());
        event.put(V3_OBSIDIAN_SPIRE_GOLEM.get(), ObsidianSpireGolemEntity.createAttributes().build());
        event.put(V3_VOLCANIC_MAGMA_SLIME.get(), VolcanicMagmaSlimeEntity.createAttributes().build());
        event.put(V3_CINDER_EMBER_WISP.get(), CinderEmberWispEntity.createAttributes().build());
    }

    /** Mod-bus listener binding natural spawn placements across volcanic biomes. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                V3_MOLTEN_LATEX_STRIDER.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                MoltenLatexStriderEntity::checkStriderSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                V3_OBSIDIAN_SPIRE_GOLEM.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianSpireGolemEntity::checkSpireGolemSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                V3_VOLCANIC_MAGMA_SLIME.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VolcanicMagmaSlimeEntity::checkMagmaSlimeSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                V3_CINDER_EMBER_WISP.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CinderEmberWispEntity::checkCinderWispSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
