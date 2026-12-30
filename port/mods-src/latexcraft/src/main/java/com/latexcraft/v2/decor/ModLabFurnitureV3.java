package com.latexcraft.v2.decor;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.decor.LabFurnitureBlock.BoxBounds;
import com.latexcraft.v2.decor.LabFurnitureBlock.InteractionMode;
import com.latexcraft.v2.decor.LabFurnitureBlock.ParticleProfile;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Phase v1.0.61 (Track H) registry and integration contract for 8 handcrafted Lab,
 * Containment &amp; Lounge 3D Furniture Blocks.
 *
 * <p>Kept strictly standalone and common/dedicated-server safe (zero client references): invoke
 * {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} during mod bootstrap to
 * register all 8 {@link LabFurnitureBlock}s and their matching {@link BlockItem}s without touching
 * shared v1/v2 registry files.
 *
 * <ol>
 *   <li>{@code latexcraft:bubbling_specimen_tube} — Pressurized luminescent specimen cylinder (light 11, bubble FX)</li>
 *   <li>{@code latexcraft:latex_holo_projector} — Holographic containment emitter pedestal (light 10, holo-mote FX)</li>
 *   <li>{@code latexcraft:industrial_pressure_gauge} — Brass/steel wall-or-floor pressure manifold gauge</li>
 *   <li>{@code latexcraft:neon_containment_sign} — Illuminated wall/standing containment hazard signage (light 12)</li>
 *   <li>{@code latexcraft:velvet_lounge_sofa} — Plush plum-velvet &amp; satin-black latex lounge sofa</li>
 *   <li>{@code latexcraft:obsidian_sovereign_throne} — Regal obsidian &amp; rose-crystal sovereign throne (light 4)</li>
 *   <li>{@code latexcraft:chrome_lab_desk} — Brushed-chrome &amp; obsidian lab workstation desk</li>
 *   <li>{@code latexcraft:glossy_display_plinth} — Museum-grade obsidian &amp; chrome tiered display plinth (light 5)</li>
 * </ol>
 */
public final class ModLabFurnitureV3 {

    // -------------------------------------------------------------------------
    // Canonical Block IDs — Pure-Java Integration Contract (Bootstrap-Free)
    // -------------------------------------------------------------------------

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String BUBBLING_SPECIMEN_TUBE_ID = "bubbling_specimen_tube";
    public static final String LATEX_HOLO_PROJECTOR_ID = "latex_holo_projector";
    public static final String INDUSTRIAL_PRESSURE_GAUGE_ID = "industrial_pressure_gauge";
    public static final String NEON_CONTAINMENT_SIGN_ID = "neon_containment_sign";
    public static final String VELVET_LOUNGE_SOFA_ID = "velvet_lounge_sofa";
    public static final String OBSIDIAN_SOVEREIGN_THRONE_ID = "obsidian_sovereign_throne";
    public static final String CHROME_LAB_DESK_ID = "chrome_lab_desk";
    public static final String GLOSSY_DISPLAY_PLINTH_ID = "glossy_display_plinth";

    /** Canonical ordered list of all 8 Lab, Containment &amp; Lounge furniture block IDs. */
    public static final List<String> REGISTERED_BLOCK_IDS = List.of(
            BUBBLING_SPECIMEN_TUBE_ID,
            LATEX_HOLO_PROJECTOR_ID,
            INDUSTRIAL_PRESSURE_GAUGE_ID,
            NEON_CONTAINMENT_SIGN_ID,
            VELVET_LOUNGE_SOFA_ID,
            OBSIDIAN_SOVEREIGN_THRONE_ID,
            CHROME_LAB_DESK_ID,
            GLOSSY_DISPLAY_PLINTH_ID
    );

    /** Convenience alias matching {@link #REGISTERED_BLOCK_IDS}. */
    public static final List<String> ALL_BLOCK_IDS = REGISTERED_BLOCK_IDS;

    // -------------------------------------------------------------------------
    // Light Levels & North-Facing VoxelShape Bounds (Pixel Space 0..16)
    // -------------------------------------------------------------------------

    public static final int BUBBLING_SPECIMEN_TUBE_LIGHT = 11;
    public static final int LATEX_HOLO_PROJECTOR_LIGHT = 10;
    public static final int INDUSTRIAL_PRESSURE_GAUGE_LIGHT = 0;
    public static final int NEON_CONTAINMENT_SIGN_LIGHT = 12;
    public static final int VELVET_LOUNGE_SOFA_LIGHT = 0;
    public static final int OBSIDIAN_SOVEREIGN_THRONE_LIGHT = 4;
    public static final int CHROME_LAB_DESK_LIGHT = 0;
    public static final int GLOSSY_DISPLAY_PLINTH_LIGHT = 5;

    public static final Map<String, Integer> LIGHT_LEVELS = Map.of(
            BUBBLING_SPECIMEN_TUBE_ID, BUBBLING_SPECIMEN_TUBE_LIGHT,
            LATEX_HOLO_PROJECTOR_ID, LATEX_HOLO_PROJECTOR_LIGHT,
            INDUSTRIAL_PRESSURE_GAUGE_ID, INDUSTRIAL_PRESSURE_GAUGE_LIGHT,
            NEON_CONTAINMENT_SIGN_ID, NEON_CONTAINMENT_SIGN_LIGHT,
            VELVET_LOUNGE_SOFA_ID, VELVET_LOUNGE_SOFA_LIGHT,
            OBSIDIAN_SOVEREIGN_THRONE_ID, OBSIDIAN_SOVEREIGN_THRONE_LIGHT,
            CHROME_LAB_DESK_ID, CHROME_LAB_DESK_LIGHT,
            GLOSSY_DISPLAY_PLINTH_ID, GLOSSY_DISPLAY_PLINTH_LIGHT
    );

    public static final List<BoxBounds> BUBBLING_SPECIMEN_TUBE_BOXES = List.of(
            new BoxBounds(2.5, 0.0, 2.5, 13.5, 3.2, 13.5),
            new BoxBounds(3.6, 3.2, 3.6, 12.4, 14.0, 12.4),
            new BoxBounds(4.2, 14.0, 4.2, 11.8, 16.0, 11.8)
    );

    public static final List<BoxBounds> LATEX_HOLO_PROJECTOR_BOXES = List.of(
            new BoxBounds(2.0, 0.0, 2.0, 14.0, 4.0, 14.0),
            new BoxBounds(4.0, 4.0, 4.0, 12.0, 7.2, 12.0),
            new BoxBounds(5.0, 7.2, 5.0, 11.0, 14.8, 11.0)
    );

    public static final List<BoxBounds> INDUSTRIAL_PRESSURE_GAUGE_BOXES = List.of(
            new BoxBounds(3.0, 2.0, 14.0, 13.0, 14.0, 16.0),
            new BoxBounds(3.6, 4.8, 9.8, 12.4, 13.6, 14.0),
            new BoxBounds(6.0, 0.0, 11.0, 10.0, 4.8, 14.6)
    );

    public static final List<BoxBounds> NEON_CONTAINMENT_SIGN_BOXES = List.of(
            new BoxBounds(1.2, 3.6, 11.4, 14.8, 12.4, 16.0),
            new BoxBounds(7.0, 0.0, 14.0, 9.0, 3.6, 15.8)
    );

    public static final List<BoxBounds> VELVET_LOUNGE_SOFA_BOXES = List.of(
            new BoxBounds(0.2, 0.0, 1.4, 15.8, 7.8, 15.0),
            new BoxBounds(0.0, 7.8, 1.6, 2.4, 11.4, 14.6),
            new BoxBounds(13.6, 7.8, 1.6, 16.0, 11.4, 14.6),
            new BoxBounds(1.8, 7.8, 12.0, 14.2, 15.2, 15.2)
    );

    public static final List<BoxBounds> OBSIDIAN_SOVEREIGN_THRONE_BOXES = List.of(
            new BoxBounds(1.0, 0.0, 1.2, 15.0, 6.2, 15.0),
            new BoxBounds(1.0, 6.2, 1.6, 3.2, 10.4, 14.6),
            new BoxBounds(12.8, 6.2, 1.6, 15.0, 10.4, 14.6),
            new BoxBounds(1.6, 6.2, 12.0, 14.4, 16.0, 14.8)
    );

    public static final List<BoxBounds> CHROME_LAB_DESK_BOXES = List.of(
            new BoxBounds(0.0, 11.2, 1.0, 16.0, 13.8, 15.0),
            new BoxBounds(0.6, 0.0, 1.6, 2.4, 11.2, 14.4),
            new BoxBounds(9.8, 0.0, 1.6, 15.4, 11.2, 14.4)
    );

    public static final List<BoxBounds> GLOSSY_DISPLAY_PLINTH_BOXES = List.of(
            new BoxBounds(1.2, 0.0, 1.2, 14.8, 2.8, 14.8),
            new BoxBounds(2.6, 2.8, 2.6, 13.4, 12.2, 13.4),
            new BoxBounds(1.4, 12.2, 1.4, 14.6, 15.6, 14.6)
    );

    /** Metadata catalog for all 8 Lab, Containment &amp; Lounge furniture blocks. */
    public enum FurnitureType {
        BUBBLING_SPECIMEN_TUBE(
                BUBBLING_SPECIMEN_TUBE_ID,
                BUBBLING_SPECIMEN_TUBE_LIGHT,
                false,
                ParticleProfile.BUBBLING_SPECIMEN,
                InteractionMode.SPECIMEN_BUBBLE_TOGGLE,
                BUBBLING_SPECIMEN_TUBE_BOXES
        ),
        LATEX_HOLO_PROJECTOR(
                LATEX_HOLO_PROJECTOR_ID,
                LATEX_HOLO_PROJECTOR_LIGHT,
                false,
                ParticleProfile.HOLO_PROJECTOR,
                InteractionMode.HOLO_BOSS_CYCLE,
                LATEX_HOLO_PROJECTOR_BOXES
        ),
        INDUSTRIAL_PRESSURE_GAUGE(
                INDUSTRIAL_PRESSURE_GAUGE_ID,
                INDUSTRIAL_PRESSURE_GAUGE_LIGHT,
                true,
                ParticleProfile.NONE,
                InteractionMode.NONE,
                INDUSTRIAL_PRESSURE_GAUGE_BOXES
        ),
        NEON_CONTAINMENT_SIGN(
                NEON_CONTAINMENT_SIGN_ID,
                NEON_CONTAINMENT_SIGN_LIGHT,
                true,
                ParticleProfile.NONE,
                InteractionMode.NONE,
                NEON_CONTAINMENT_SIGN_BOXES
        ),
        VELVET_LOUNGE_SOFA(
                VELVET_LOUNGE_SOFA_ID,
                VELVET_LOUNGE_SOFA_LIGHT,
                false,
                ParticleProfile.NONE,
                InteractionMode.SITTABLE_SOFA,
                VELVET_LOUNGE_SOFA_BOXES
        ),
        OBSIDIAN_SOVEREIGN_THRONE(
                OBSIDIAN_SOVEREIGN_THRONE_ID,
                OBSIDIAN_SOVEREIGN_THRONE_LIGHT,
                false,
                ParticleProfile.NONE,
                InteractionMode.SITTABLE_THRONE,
                OBSIDIAN_SOVEREIGN_THRONE_BOXES
        ),
        CHROME_LAB_DESK(
                CHROME_LAB_DESK_ID,
                CHROME_LAB_DESK_LIGHT,
                false,
                ParticleProfile.NONE,
                InteractionMode.NONE,
                CHROME_LAB_DESK_BOXES
        ),
        GLOSSY_DISPLAY_PLINTH(
                GLOSSY_DISPLAY_PLINTH_ID,
                GLOSSY_DISPLAY_PLINTH_LIGHT,
                false,
                ParticleProfile.NONE,
                InteractionMode.NONE,
                GLOSSY_DISPLAY_PLINTH_BOXES
        );

        private final String blockId;
        private final int lightLevel;
        private final boolean preferWallFacing;
        private final ParticleProfile particleProfile;
        private final InteractionMode interactionMode;
        private final List<BoxBounds> northBoxes;

        FurnitureType(
                String blockId,
                int lightLevel,
                boolean preferWallFacing,
                ParticleProfile particleProfile,
                InteractionMode interactionMode,
                List<BoxBounds> northBoxes
        ) {
            this.blockId = blockId;
            this.lightLevel = lightLevel;
            this.preferWallFacing = preferWallFacing;
            this.particleProfile = particleProfile;
            this.interactionMode = interactionMode;
            this.northBoxes = northBoxes;
        }

        public String blockId() {
            return blockId;
        }

        public int lightLevel() {
            return lightLevel;
        }

        public boolean preferWallFacing() {
            return preferWallFacing;
        }

        public ParticleProfile particleProfile() {
            return particleProfile;
        }

        public InteractionMode interactionMode() {
            return interactionMode;
        }

        public List<BoxBounds> northBoxes() {
            return northBoxes;
        }
    }

    private static volatile RegisteredLabFurniture registered;

    private ModLabFurnitureV3() {}

    /**
     * Registers all 8 Lab, Containment &amp; Lounge 3D furniture blocks and their matching
     * {@link BlockItem}s into the caller-supplied NeoForge {@link DeferredRegister}s.
     */
    public static RegisteredLabFurniture register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredBlock<LabFurnitureBlock> bubblingSpecimenTube = registerFurniture(
                blocks,
                FurnitureType.BUBBLING_SPECIMEN_TUBE,
                ModLabFurnitureV3::specimenTubeProps
        );
        DeferredBlock<LabFurnitureBlock> latexHoloProjector = registerFurniture(
                blocks,
                FurnitureType.LATEX_HOLO_PROJECTOR,
                ModLabFurnitureV3::holoProjectorProps
        );
        DeferredBlock<LabFurnitureBlock> industrialPressureGauge = registerFurniture(
                blocks,
                FurnitureType.INDUSTRIAL_PRESSURE_GAUGE,
                ModLabFurnitureV3::pressureGaugeProps
        );
        DeferredBlock<LabFurnitureBlock> neonContainmentSign = registerFurniture(
                blocks,
                FurnitureType.NEON_CONTAINMENT_SIGN,
                ModLabFurnitureV3::neonSignProps
        );
        DeferredBlock<LabFurnitureBlock> velvetLoungeSofa = registerFurniture(
                blocks,
                FurnitureType.VELVET_LOUNGE_SOFA,
                ModLabFurnitureV3::velvetSofaProps
        );
        DeferredBlock<LabFurnitureBlock> obsidianSovereignThrone = registerFurniture(
                blocks,
                FurnitureType.OBSIDIAN_SOVEREIGN_THRONE,
                ModLabFurnitureV3::sovereignThroneProps
        );
        DeferredBlock<LabFurnitureBlock> chromeLabDesk = registerFurniture(
                blocks,
                FurnitureType.CHROME_LAB_DESK,
                ModLabFurnitureV3::chromeLabDeskProps
        );
        DeferredBlock<LabFurnitureBlock> glossyDisplayPlinth = registerFurniture(
                blocks,
                FurnitureType.GLOSSY_DISPLAY_PLINTH,
                ModLabFurnitureV3::displayPlinthProps
        );

        DeferredItem<BlockItem> bubblingSpecimenTubeItem = items.registerSimpleBlockItem(bubblingSpecimenTube);
        DeferredItem<BlockItem> latexHoloProjectorItem = items.registerSimpleBlockItem(latexHoloProjector);
        DeferredItem<BlockItem> industrialPressureGaugeItem = items.registerSimpleBlockItem(industrialPressureGauge);
        DeferredItem<BlockItem> neonContainmentSignItem = items.registerSimpleBlockItem(neonContainmentSign);
        DeferredItem<BlockItem> velvetLoungeSofaItem = items.registerSimpleBlockItem(velvetLoungeSofa);
        DeferredItem<BlockItem> obsidianSovereignThroneItem = items.registerSimpleBlockItem(obsidianSovereignThrone);
        DeferredItem<BlockItem> chromeLabDeskItem = items.registerSimpleBlockItem(chromeLabDesk);
        DeferredItem<BlockItem> glossyDisplayPlinthItem = items.registerSimpleBlockItem(glossyDisplayPlinth);

        RegisteredLabFurniture result = new RegisteredLabFurniture(
                bubblingSpecimenTube,
                latexHoloProjector,
                industrialPressureGauge,
                neonContainmentSign,
                velvetLoungeSofa,
                obsidianSovereignThrone,
                chromeLabDesk,
                glossyDisplayPlinth,
                bubblingSpecimenTubeItem,
                latexHoloProjectorItem,
                industrialPressureGaugeItem,
                neonContainmentSignItem,
                velvetLoungeSofaItem,
                obsidianSovereignThroneItem,
                chromeLabDeskItem,
                glossyDisplayPlinthItem
        );
        registered = result;
        return result;
    }

    /** Returns the most recently registered furniture holders, or {@code null} if not yet wired. */
    public static RegisteredLabFurniture getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredLabFurniture(
            DeferredBlock<LabFurnitureBlock> bubblingSpecimenTube,
            DeferredBlock<LabFurnitureBlock> latexHoloProjector,
            DeferredBlock<LabFurnitureBlock> industrialPressureGauge,
            DeferredBlock<LabFurnitureBlock> neonContainmentSign,
            DeferredBlock<LabFurnitureBlock> velvetLoungeSofa,
            DeferredBlock<LabFurnitureBlock> obsidianSovereignThrone,
            DeferredBlock<LabFurnitureBlock> chromeLabDesk,
            DeferredBlock<LabFurnitureBlock> glossyDisplayPlinth,
            DeferredItem<BlockItem> bubblingSpecimenTubeItem,
            DeferredItem<BlockItem> latexHoloProjectorItem,
            DeferredItem<BlockItem> industrialPressureGaugeItem,
            DeferredItem<BlockItem> neonContainmentSignItem,
            DeferredItem<BlockItem> velvetLoungeSofaItem,
            DeferredItem<BlockItem> obsidianSovereignThroneItem,
            DeferredItem<BlockItem> chromeLabDeskItem,
            DeferredItem<BlockItem> glossyDisplayPlinthItem
    ) {
        public List<DeferredBlock<LabFurnitureBlock>> blocksAsList() {
            return List.of(
                    bubblingSpecimenTube,
                    latexHoloProjector,
                    industrialPressureGauge,
                    neonContainmentSign,
                    velvetLoungeSofa,
                    obsidianSovereignThrone,
                    chromeLabDesk,
                    glossyDisplayPlinth
            );
        }

        public List<DeferredItem<BlockItem>> itemsAsList() {
            return List.of(
                    bubblingSpecimenTubeItem,
                    latexHoloProjectorItem,
                    industrialPressureGaugeItem,
                    neonContainmentSignItem,
                    velvetLoungeSofaItem,
                    obsidianSovereignThroneItem,
                    chromeLabDeskItem,
                    glossyDisplayPlinthItem
            );
        }
    }

    private static DeferredBlock<LabFurnitureBlock> registerFurniture(
            DeferredRegister.Blocks blocks,
            FurnitureType type,
            java.util.function.Supplier<BlockBehaviour.Properties> propsSupplier
    ) {
        return blocks.registerBlock(
                type.blockId(),
                props -> new LabFurnitureBlock(
                        props,
                        type.northBoxes(),
                        type.preferWallFacing(),
                        type.particleProfile(),
                        type.interactionMode()
                ),
                propsSupplier
        );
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

    private static BlockBehaviour.Properties specimenTubeProps() {
        return baseNonOccluding(MapColor.COLOR_CYAN, BUBBLING_SPECIMEN_TUBE_LIGHT)
                .strength(3.0F, 8.0F)
                .sound(BlockSoundSets.GLASS);
    }

    private static BlockBehaviour.Properties holoProjectorProps() {
        return baseNonOccluding(MapColor.COLOR_LIGHT_BLUE, LATEX_HOLO_PROJECTOR_LIGHT)
                .strength(3.5F, 10.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties pressureGaugeProps() {
        return baseNonOccluding(MapColor.METAL, INDUSTRIAL_PRESSURE_GAUGE_LIGHT)
                .strength(3.5F, 10.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties neonSignProps() {
        return baseNonOccluding(MapColor.COLOR_PINK, NEON_CONTAINMENT_SIGN_LIGHT)
                .strength(3.0F, 8.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties velvetSofaProps() {
        return baseNonOccluding(MapColor.COLOR_PURPLE, VELVET_LOUNGE_SOFA_LIGHT)
                .strength(1.8F, 4.5F)
                .sound(BlockSoundSets.WOOL);
    }

    private static BlockBehaviour.Properties sovereignThroneProps() {
        return baseNonOccluding(MapColor.COLOR_BLACK, OBSIDIAN_SOVEREIGN_THRONE_LIGHT)
                .strength(5.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.BASALT);
    }

    private static BlockBehaviour.Properties chromeLabDeskProps() {
        return baseNonOccluding(MapColor.METAL, CHROME_LAB_DESK_LIGHT)
                .strength(4.0F, 12.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.METAL);
    }

    private static BlockBehaviour.Properties displayPlinthProps() {
        return baseNonOccluding(MapColor.COLOR_BLACK, GLOSSY_DISPLAY_PLINTH_LIGHT)
                .strength(4.5F, 16.0F)
                .requiresCorrectToolForDrops()
                .sound(BlockSoundSets.DEEPSLATE_BRICKS);
    }
}
