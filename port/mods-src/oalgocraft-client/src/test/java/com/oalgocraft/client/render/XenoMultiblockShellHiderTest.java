package com.oalgocraft.client.render;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.util.HashSet;
import java.util.Set;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

class XenoMultiblockShellHiderTest {
    @Test
    void alloyFoundryGlassWindowsAreHidden() {
        // AlloyFoundry 3x3x3:
        // y=0: all casings; y=1: BCB / GAG / BBB; y=2: BBB / BGB / BBB
        Set<BlockPos> formed = new HashSet<>();
        Set<BlockPos> glass = new HashSet<>();
        for (int x = 0; x < 3; x++) {
            for (int y = 0; y < 3; y++) {
                for (int z = 0; z < 3; z++) {
                    BlockPos p = new BlockPos(x, y, z);
                    if (x == 1 && y == 1 && z == 1) {
                        continue; // interior air
                    }
                    if ((y == 1 && z == 1 && (x == 0 || x == 2))
                            || (y == 2 && x == 1 && z == 1)) {
                        glass.add(p);
                    } else {
                        formed.add(p);
                    }
                }
            }
        }
        for (BlockPos gp : glass) {
            assertTrue(
                    XenoMultiblockShellHider.shouldHideCyberGlass(glass::contains, formed::contains, gp),
                    "Expected AlloyFoundry glass at " + gp + " to be hidden");
        }
    }

    @Test
    void pyroDomeMultiBlockGlassPaneIsHidden() {
        // PyroDome 3x3x3: y=0 perimeter casings (S), y=1 & y=2 all cyber_machine_glass (G)
        Set<BlockPos> formed = new HashSet<>();
        Set<BlockPos> glass = new HashSet<>();
        for (int x = 0; x < 3; x++) {
            for (int z = 0; z < 3; z++) {
                if (!(x == 1 && z == 1)) {
                    formed.add(new BlockPos(x, 0, z));
                }
                if (!(x == 1 && z == 1)) {
                    glass.add(new BlockPos(x, 1, z));
                }
                glass.add(new BlockPos(x, 2, z));
            }
        }
        // Even the top-center glass block (1,2,1), 2 steps away from y=0 casings, must be hidden
        assertTrue(XenoMultiblockShellHider.shouldHideCyberGlass(
                glass::contains, formed::contains, new BlockPos(1, 2, 1)));
        assertTrue(XenoMultiblockShellHider.shouldHideCyberGlass(
                glass::contains, formed::contains, new BlockPos(0, 1, 0)));
    }

    @Test
    void standaloneDecorativeGlassRemainsVisible() {
        Set<BlockPos> formed = new HashSet<>();
        Set<BlockPos> glass = new HashSet<>();
        // Standalone glass block far from any multiblock
        BlockPos solo = new BlockPos(10, 5, 10);
        glass.add(solo);
        assertFalse(XenoMultiblockShellHider.shouldHideCyberGlass(glass::contains, formed::contains, solo));

        // Decorative glass touching a single formed casing block
        BlockPos besideOne = new BlockPos(20, 5, 20);
        glass.add(besideOne);
        formed.add(new BlockPos(21, 5, 20));
        assertFalse(XenoMultiblockShellHider.shouldHideCyberGlass(glass::contains, formed::contains, besideOne));

        // Decorative 3x3 glass wall touching only 2 formed casings
        Set<BlockPos> wallGlass = new HashSet<>();
        Set<BlockPos> twoCasings = Set.of(new BlockPos(30, 4, 30), new BlockPos(31, 4, 30));
        for (int x = 30; x <= 32; x++) {
            for (int y = 5; y <= 7; y++) {
                wallGlass.add(new BlockPos(x, y, 30));
            }
        }
        assertFalse(XenoMultiblockShellHider.shouldHideCyberGlass(
                wallGlass::contains, twoCasings::contains, new BlockPos(31, 6, 30)));
    }

    @Test
    void mixinPluginGatesSodiumMixinsByClassPresence() {
        String accessor = "com.oalgocraft.client.mixin.SodiumAbstractBlockRenderContextAccessor";
        String renderer = "com.oalgocraft.client.mixin.SodiumBlockRendererMixin";
        String accessorTarget = "net.caffeinemc.mods.sodium.client.render.model.AbstractBlockRenderContext";
        String rendererTarget = "net.caffeinemc.mods.sodium.client.render.chunk.compile.pipeline.BlockRenderer";

        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(accessorTarget, accessor, name -> false));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(rendererTarget, renderer, name -> false));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(accessorTarget, accessor, accessorTarget::equals));
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(rendererTarget, renderer, rendererTarget::equals));
    }
}
