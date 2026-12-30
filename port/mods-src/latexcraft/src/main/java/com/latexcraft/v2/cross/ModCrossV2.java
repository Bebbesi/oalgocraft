package com.latexcraft.v2.cross;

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
 * Self-contained v2 registry for the St. Andrew's Cross apparatus ({@code latexcraft:st_andrews_cross}),
 * its {@link BlockItem}, and its lightweight seat entity ({@code latexcraft:cross_seat}).
 *
 * <p>Hooked into the mod event bus by {@code w5-int-registries} via {@link #register(IEventBus)}.
 */
public final class ModCrossV2 {
    public static final String CROSS_SEAT_ID = "cross_seat";

    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredBlock<StAndrewsCrossBlock> ST_ANDREWS_CROSS =
            BLOCKS.registerBlock(
                    ModIdsV2.ST_ANDREWS_CROSS,
                    StAndrewsCrossBlock::new,
                    () -> BlockBehaviour.Properties.of()
                            .mapColor(MapColor.COLOR_BLACK)
                            .strength(3.5F, 10.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .pushReaction(PushReaction.IMMOVEABLE)
                            .sound(BlockSoundSets.METAL)
                            .isSuffocating((state, level, pos) -> false)
                            .isViewBlocking((state, level, pos, aabb) -> false)
            );

    public static final DeferredItem<BlockItem> ST_ANDREWS_CROSS_ITEM =
            ITEMS.registerSimpleBlockItem(ST_ANDREWS_CROSS);

    public static final DeferredHolder<EntityType<?>, EntityType<CrossSeatEntity>> CROSS_SEAT =
            ENTITIES.registerEntityType(
                    CROSS_SEAT_ID,
                    CrossSeatEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.01F, 0.01F)
                            .noSummon()
                            .noSave()
                            .noLootTable()
                            .fireImmune()
                            .clientTrackingRange(32)
                            .updateInterval(2)
            );

    private ModCrossV2() {}

    /** Attaches all St. Andrew's Cross registries to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        ENTITIES.register(modEventBus);
    }

    /** Ensures static class initialization completes during mod init. */
    public static void init() {}
}
