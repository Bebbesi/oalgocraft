package com.latexcraft.v2.entity.boss;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.prison.LeviathanAltarBlock;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Deferred registrations and altar summon helpers for the dimensional boss
 * {@code latexcraft:latex_leviathan} and its spawn egg.
 *
 * <p>Wired by {@code w5-int-registries}:
 * <ul>
 *   <li>Common mod bus: {@link #register(IEventBus)} (also binds {@link LeviathanAltarBlock#setSummonHandler})</li>
 *   <li>Attributes event: {@code modEventBus.addListener(ModBossLeviathanV2::registerAttributes)}</li>
 *   <li>Client renderer ({@code Dist.CLIENT}): bind {@link #LATEX_LEVIATHAN} to
 *       {@code LatexLeviathanRenderer::new} and register
 *       {@code LatexLeviathanModel.LAYER_LOCATION} with
 *       {@code LatexLeviathanModel::createBodyLayer}.</li>
 * </ul>
 */
public final class ModBossLeviathanV2 {
    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<LatexLeviathanEntity>>
            LATEX_LEVIATHAN =
                    ENTITIES.registerEntityType(
                            ModIdsV2.LATEX_LEVIATHAN,
                            LatexLeviathanEntity::new,
                            MobCategory.MONSTER,
                            builder -> builder
                                    .sized(2.2F, 4.2F)
                                    .eyeHeight(3.4F)
                                    .fireImmune()
                                    .clientTrackingRange(12)
                                    .updateInterval(2));

    public static final DeferredItem<SpawnEggItem> LATEX_LEVIATHAN_SPAWN_EGG =
            ITEMS.registerItem(
                    ModIdsV2.LATEX_LEVIATHAN_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(LATEX_LEVIATHAN.get()));

    private ModBossLeviathanV2() {}

    /** Attaches boss entity and spawn-egg registers to the mod event bus and binds the altar hook. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        bindAltarHook();
    }

    /** Binds {@link #summonFromAltar} as the active {@link LeviathanAltarBlock} summon handler. */
    public static void bindAltarHook() {
        LeviathanAltarBlock.setSummonHandler(ModBossLeviathanV2::summonFromAltar);
    }

    /** Ensures static holders are initialized. */
    public static void init() {}

    /** Builds default attributes for {@link LatexLeviathanEntity}. */
    public static AttributeSupplier createAttributes() {
        return LatexLeviathanEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(LATEX_LEVIATHAN.get(), createAttributes());
    }

    /**
     * Altar callback matching {@link LeviathanAltarBlock.LeviathanSummonHandler}.
     * Spawns {@link LatexLeviathanEntity} cleanly above the altar dais and triggers its awakening roar.
     */
    public static boolean summonFromAltar(
            ServerLevel level,
            BlockPos altarPos,
            BlockState state,
            @Nullable Player triggerPlayer
    ) {
        return summonBoss(level, altarPos.above(2), triggerPlayer) != null;
    }

    /**
     * Direct summon helper for summoning {@code latexcraft:latex_leviathan} at {@code spawnPos}.
     *
     * @param level target server level
     * @param spawnPos block position to center the boss on
     * @param triggerPlayer optional player who triggered the summoning (targeted if survival/adventure)
     * @return the newly spawned boss entity, or {@code null} if spawning failed
     */
    public static @Nullable LatexLeviathanEntity summonBoss(
            ServerLevel level,
            BlockPos spawnPos,
            @Nullable Player triggerPlayer
    ) {
        LatexLeviathanEntity boss = LATEX_LEVIATHAN.get().create(level, EntitySpawnReason.EVENT);
        if (boss == null) {
            return null;
        }
        boss.setPos(spawnPos.getX() + 0.5, spawnPos.getY(), spawnPos.getZ() + 0.5);
        if (triggerPlayer != null) {
            double dx = triggerPlayer.getX() - boss.getX();
            double dz = triggerPlayer.getZ() - boss.getZ();
            float yaw = (float) (Math.toDegrees(Math.atan2(dz, dx)) - 90.0);
            boss.setYRot(yaw);
            boss.setYHeadRot(yaw);
            boss.yBodyRot = yaw;
        }
        if (!level.addFreshEntity(boss)) {
            return null;
        }
        boss.onSummonedByAltar(level, triggerPlayer);
        return boss;
    }
}
