package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.InteractiveStatueBannerBlock.StatueKind;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jetbrains.annotations.Nullable;

/**
 * Standalone Wave v1.0.62 Track L registry for:
 * <ol>
 *   <li>{@code latexcraft:decor_seat} — Lightweight invisible {@link DecorSeatEntity} backing
 *       sittable {@code velvet_lounge_sofa} &amp; {@code obsidian_sovereign_throne}.</li>
 *   <li>4 Sculpted 3D Statues &amp; Banners ({@link InteractiveStatueBannerBlock}, all
 *       {@code SimpleWaterloggedBlock}, zero Z-fighting, Studio LabPBR 1.3):
 *       <ul>
 *         <li>{@code latexcraft:velvet_banner_pillar}</li>
 *         <li>{@code latexcraft:chrome_eagle_banner}</li>
 *         <li>{@code latexcraft:abyssal_tentacle_fountain}</li>
 *         <li>{@code latexcraft:crystal_resonance_bell}</li>
 *       </ul>
 *   </li>
 * </ol>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client rendering references).
 */
public final class ModInteractiveDecorV4 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String DECOR_SEAT_ID = "decor_seat";

    public static final String VELVET_BANNER_PILLAR_ID = "velvet_banner_pillar";
    public static final String CHROME_EAGLE_BANNER_ID = "chrome_eagle_banner";
    public static final String ABYSSAL_TENTACLE_FOUNTAIN_ID = "abyssal_tentacle_fountain";
    public static final String CRYSTAL_RESONANCE_BELL_ID = "crystal_resonance_bell";

    /** Canonical ordered list of all 4 v1.0.62 sculpted 3D statue &amp; banner block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            VELVET_BANNER_PILLAR_ID,
            CHROME_EAGLE_BANNER_ID,
            ABYSSAL_TENTACLE_FOUNTAIN_ID,
            CRYSTAL_RESONANCE_BELL_ID
    );

    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    public static final int VELVET_BANNER_PILLAR_LIGHT = 6;
    public static final int CHROME_EAGLE_BANNER_LIGHT = 6;
    public static final int ABYSSAL_TENTACLE_FOUNTAIN_LIGHT = 10;
    public static final int CRYSTAL_RESONANCE_BELL_LIGHT = 9;

    public static final Map<String, Integer> LIGHT_LEVELS = Map.of(
            VELVET_BANNER_PILLAR_ID, VELVET_BANNER_PILLAR_LIGHT,
            CHROME_EAGLE_BANNER_ID, CHROME_EAGLE_BANNER_LIGHT,
            ABYSSAL_TENTACLE_FOUNTAIN_ID, ABYSSAL_TENTACLE_FOUNTAIN_LIGHT,
            CRYSTAL_RESONANCE_BELL_ID, CRYSTAL_RESONANCE_BELL_LIGHT
    );

    public static final List<BoxBounds> VELVET_BANNER_PILLAR_BOXES = List.of(
            new BoxBounds(2.5, 0.0, 2.5, 13.5, 2.6, 13.5),
            new BoxBounds(4.8, 2.6, 5.2, 11.2, 13.2, 11.6),
            new BoxBounds(3.6, 13.2, 4.0, 12.4, 15.8, 12.0),
            new BoxBounds(3.8, 3.0, 3.8, 12.2, 12.8, 5.2)
    );

    public static final List<BoxBounds> CHROME_EAGLE_BANNER_BOXES = List.of(
            new BoxBounds(3.0, 0.0, 3.0, 13.0, 2.4, 13.0),
            new BoxBounds(6.6, 2.4, 6.6, 9.4, 12.0, 9.4),
            new BoxBounds(1.4, 11.0, 5.8, 14.6, 15.8, 10.2),
            new BoxBounds(4.2, 3.0, 4.8, 11.8, 11.2, 6.6)
    );

    public static final List<BoxBounds> ABYSSAL_TENTACLE_FOUNTAIN_BOXES = List.of(
            new BoxBounds(1.2, 0.0, 1.2, 14.8, 3.0, 14.8),
            new BoxBounds(1.8, 3.0, 1.8, 14.2, 7.6, 14.2),
            new BoxBounds(4.0, 7.6, 4.0, 12.0, 15.6, 12.0)
    );

    public static final List<BoxBounds> CRYSTAL_RESONANCE_BELL_BOXES = List.of(
            new BoxBounds(1.8, 0.0, 3.8, 14.2, 2.4, 12.2),
            new BoxBounds(2.0, 2.4, 6.4, 4.4, 14.2, 9.6),
            new BoxBounds(11.6, 2.4, 6.4, 14.0, 14.2, 9.6),
            new BoxBounds(1.6, 13.6, 5.8, 14.4, 15.8, 10.2),
            new BoxBounds(5.0, 4.2, 5.0, 11.0, 12.8, 11.0)
    );

    public enum StatueBannerSpec {
        VELVET_BANNER_PILLAR(
                VELVET_BANNER_PILLAR_ID,
                StatueKind.VELVET_BANNER_PILLAR,
                VELVET_BANNER_PILLAR_LIGHT,
                VELVET_BANNER_PILLAR_BOXES
        ),
        CHROME_EAGLE_BANNER(
                CHROME_EAGLE_BANNER_ID,
                StatueKind.CHROME_EAGLE_BANNER,
                CHROME_EAGLE_BANNER_LIGHT,
                CHROME_EAGLE_BANNER_BOXES
        ),
        ABYSSAL_TENTACLE_FOUNTAIN(
                ABYSSAL_TENTACLE_FOUNTAIN_ID,
                StatueKind.ABYSSAL_TENTACLE_FOUNTAIN,
                ABYSSAL_TENTACLE_FOUNTAIN_LIGHT,
                ABYSSAL_TENTACLE_FOUNTAIN_BOXES
        ),
        CRYSTAL_RESONANCE_BELL(
                CRYSTAL_RESONANCE_BELL_ID,
                StatueKind.CRYSTAL_RESONANCE_BELL,
                CRYSTAL_RESONANCE_BELL_LIGHT,
                CRYSTAL_RESONANCE_BELL_BOXES
        );

        private final String blockId;
        private final StatueKind kind;
        private final int lightLevel;
        private final List<BoxBounds> northBoxes;

        StatueBannerSpec(String blockId, StatueKind kind, int lightLevel, List<BoxBounds> northBoxes) {
            this.blockId = blockId;
            this.kind = kind;
            this.lightLevel = lightLevel;
            this.northBoxes = northBoxes;
        }

        public String blockId() {
            return blockId;
        }

        public StatueKind kind() {
            return kind;
        }

        public int lightLevel() {
            return lightLevel;
        }

        public List<BoxBounds> northBoxes() {
            return northBoxes;
        }
    }

    private static volatile RegisteredInteractiveDecor registered;
    private static volatile DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> seatEntityType;

    private ModInteractiveDecorV4() {}

    /** Registers all 4 statues/banners, their {@link BlockItem}s, and {@code latexcraft:decor_seat}. */
    public static RegisteredInteractiveDecor register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items,
            DeferredRegister.Entities entities
    ) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");
        DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> seat = registerEntities(entities);
        return registerInternal(blocks, items, seat);
    }

    /** Registers all 4 statues/banners and their {@link BlockItem}s (entity registered separately). */
    public static RegisteredInteractiveDecor register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        return registerInternal(blocks, items, seatEntityType);
    }

    /** Registers only the lightweight {@code latexcraft:decor_seat} entity type. */
    public static DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> registerEntities(
            DeferredRegister.Entities entities
    ) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");
        DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> holder = entities.registerEntityType(
                DECOR_SEAT_ID,
                DecorSeatEntity::new,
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
        seatEntityType = holder;
        return holder;
    }

    private static RegisteredInteractiveDecor registerInternal(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items,
            @Nullable DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> seat
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<InteractiveStatueBannerBlock> velvetBannerPillar = blocks.registerBlock(
                VELVET_BANNER_PILLAR_ID,
                props -> new InteractiveStatueBannerBlock(
                        props, StatueKind.VELVET_BANNER_PILLAR, VELVET_BANNER_PILLAR_BOXES),
                ModInteractiveDecorV4::velvetBannerProps
        );
        DeferredBlock<InteractiveStatueBannerBlock> chromeEagleBanner = blocks.registerBlock(
                CHROME_EAGLE_BANNER_ID,
                props -> new InteractiveStatueBannerBlock(
                        props, StatueKind.CHROME_EAGLE_BANNER, CHROME_EAGLE_BANNER_BOXES),
                ModInteractiveDecorV4::chromeEagleProps
        );
        DeferredBlock<InteractiveStatueBannerBlock> abyssalTentacleFountain = blocks.registerBlock(
                ABYSSAL_TENTACLE_FOUNTAIN_ID,
                props -> new InteractiveStatueBannerBlock(
                        props, StatueKind.ABYSSAL_TENTACLE_FOUNTAIN, ABYSSAL_TENTACLE_FOUNTAIN_BOXES),
                ModInteractiveDecorV4::fountainProps
        );
        DeferredBlock<InteractiveStatueBannerBlock> crystalResonanceBell = blocks.registerBlock(
                CRYSTAL_RESONANCE_BELL_ID,
                props -> new InteractiveStatueBannerBlock(
                        props, StatueKind.CRYSTAL_RESONANCE_BELL, CRYSTAL_RESONANCE_BELL_BOXES),
                ModInteractiveDecorV4::bellProps
        );

        DeferredItem<BlockItem> velvetBannerPillarItem = items.registerSimpleBlockItem(velvetBannerPillar);
        DeferredItem<BlockItem> chromeEagleBannerItem = items.registerSimpleBlockItem(chromeEagleBanner);
        DeferredItem<BlockItem> abyssalTentacleFountainItem = items.registerSimpleBlockItem(abyssalTentacleFountain);
        DeferredItem<BlockItem> crystalResonanceBellItem = items.registerSimpleBlockItem(crystalResonanceBell);

        RegisteredInteractiveDecor result = new RegisteredInteractiveDecor(
                velvetBannerPillar,
                chromeEagleBanner,
                abyssalTentacleFountain,
                crystalResonanceBell,
                velvetBannerPillarItem,
                chromeEagleBannerItem,
                abyssalTentacleFountainItem,
                crystalResonanceBellItem,
                seat
        );
        registered = result;
        return result;
    }

    public static @Nullable RegisteredInteractiveDecor getRegistered() {
        return registered;
    }

    public static @Nullable DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> getSeatEntityType() {
        return seatEntityType;
    }

    public static @Nullable EntityType<DecorSeatEntity> resolveSeatEntityType() {
        DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> holder = seatEntityType;
        if (holder == null || !holder.isBound()) {
            return null;
        }
        return holder.get();
    }

    public record RegisteredInteractiveDecor(
            DeferredBlock<InteractiveStatueBannerBlock> velvetBannerPillar,
            DeferredBlock<InteractiveStatueBannerBlock> chromeEagleBanner,
            DeferredBlock<InteractiveStatueBannerBlock> abyssalTentacleFountain,
            DeferredBlock<InteractiveStatueBannerBlock> crystalResonanceBell,
            DeferredItem<BlockItem> velvetBannerPillarItem,
            DeferredItem<BlockItem> chromeEagleBannerItem,
            DeferredItem<BlockItem> abyssalTentacleFountainItem,
            DeferredItem<BlockItem> crystalResonanceBellItem,
            @Nullable DeferredHolder<EntityType<?>, EntityType<DecorSeatEntity>> decorSeat
    ) {
        public List<DeferredBlock<InteractiveStatueBannerBlock>> blocksAsList() {
            return List.of(
                    velvetBannerPillar,
                    chromeEagleBanner,
                    abyssalTentacleFountain,
                    crystalResonanceBell
            );
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(
                    velvetBannerPillarItem,
                    chromeEagleBannerItem,
                    abyssalTentacleFountainItem,
                    crystalResonanceBellItem
            );
        }
    }

    private static BlockBehaviour.Properties baseNonOccluding(MapColor color, int lightLevel) {
        BlockBehaviour.Properties props = BlockBehaviour.Properties.of()
                .mapColor(color)
                .noOcclusion()
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
        if (lightLevel > 0) {
            props = props.lightLevel(state -> lightLevel);
        }
        return props;
    }

    private static BlockBehaviour.Properties velvetBannerProps() {
        return baseNonOccluding(MapColor.COLOR_PURPLE, VELVET_BANNER_PILLAR_LIGHT)
                .strength(3.2F, 10.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.BASALT);
    }

    private static BlockBehaviour.Properties chromeEagleProps() {
        return baseNonOccluding(MapColor.METAL, CHROME_EAGLE_BANNER_LIGHT)
                .strength(3.8F, 12.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties fountainProps() {
        return baseNonOccluding(MapColor.COLOR_BLACK, ABYSSAL_TENTACLE_FOUNTAIN_LIGHT)
                .strength(4.2F, 16.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.DEEPSLATE_BRICKS);
    }

    private static BlockBehaviour.Properties bellProps() {
        return baseNonOccluding(MapColor.COLOR_PINK, CRYSTAL_RESONANCE_BELL_LIGHT)
                .strength(3.6F, 12.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.AMETHYST_BLOCK);
    }
}
