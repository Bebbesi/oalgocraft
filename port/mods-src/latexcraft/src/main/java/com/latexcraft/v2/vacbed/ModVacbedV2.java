package com.latexcraft.v2.vacbed;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for the LatexCraft v2.0 Latex Vacbed ({@code latex_vacbed} block, BlockItem,
 * and lightweight invisible seat entity {@code vacbed_seat}).
 *
 * <p>Hooked into the mod event bus by {@code w5-int-registries} via {@link #register(IEventBus)}.
 * On {@code Dist.CLIENT}, {@code VACBED_SEAT} binds cleanly to vanilla
 * {@code net.minecraft.client.renderer.entity.NoopRenderer::new}.
 */
public final class ModVacbedV2 {
    public static final String VACBED_SEAT_ID = "vacbed_seat";

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredBlock<LatexVacbedBlock> LATEX_VACBED = BLOCKS.registerBlock(
            ModIdsV2.LATEX_VACBED,
            LatexVacbedBlock::new,
            () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_BLACK)
                    .strength(2.5F, 6.0F)
                    .noOcclusion()
                    .pushReaction(PushReaction.IMMOVEABLE)
                    .sound(BlockSoundSets.WOOL)
                    .isSuffocating((state, level, pos) -> false)
                    .isViewBlocking((state, level, pos, aabb) -> false)
    );

    public static final DeferredItem<BlockItem> LATEX_VACBED_ITEM =
            ITEMS.registerSimpleBlockItem(LATEX_VACBED);

    public static final DeferredHolder<EntityType<?>, EntityType<VacbedSeatEntity>> VACBED_SEAT =
            ENTITIES.registerEntityType(
                    VACBED_SEAT_ID,
                    VacbedSeatEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.01f, 0.01f)
                            .noSummon()
                            .noSave()
                            .noLootTable()
                            .fireImmune()
                            .clientTrackingRange(32)
                            .updateInterval(2)
            );

    private ModVacbedV2() {}

    /** Attaches all vacbed DeferredRegisters to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        ENTITIES.register(modEventBus);
    }

    /** Ensures static registry definitions are initialized. */
    public static void init() {}
}
