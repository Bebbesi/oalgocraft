package com.oalgocraft.core;

import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

class OalgoMixinPluginTest {
    private static final String[][] GATED_TARGETS = {
            {"cy.jdkdigital.productivebees.setup.BeeReloadListener",
                    "com.oalgocraft.core.mixin.BeeReloadListenerMixin"},
            {"com.magistuarmory.block.PaviseBlockEntity", "com.oalgocraft.core.mixin.PaviseBlockEntityMixin"},
            {"dev.propulsionteam.propulsionsimulated.content.thruster.rcs_thruster.RcsThrusterBlockEntity",
                    "com.oalgocraft.core.mixin.PropulsionRcsThrusterUnloadMixin"},
            {"com.drmangotea.tfmg.content.engines.types.AbstractSmallEngineBlockEntity",
                    "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin"},
            {"com.drmangotea.tfmg.content.engines.types.turbine_engine.TurbineEngineBlockEntity",
                    "com.oalgocraft.core.mixin.TfmgEngineBlockStatesMixin"},
            {"com.ninni.species.server.block.SpringlingEggBlock",
                    "com.oalgocraft.core.mixin.SpringlingEggBlockMixin"},
            {"quek.undergarden.compat.jei.category.InfusingJEIRecipeCategory",
                    "com.oalgocraft.core.mixin.client.UndergardenInfusingRecipeTypeMixin"},
            {"com.niko.voicespells.client.ClientEvents",
                    "com.oalgocraft.core.mixin.client.VoiceSpellsClientEventsMixin"},
            {"com.niko.voicespells.client.VoiceController",
                    "com.oalgocraft.core.mixin.client.VoiceSpellsControllerMixin"},
    };

    @Test
    void skipsOptionalMixinsWhenTargetClassIsAbsent() {
        for (String[] pair : GATED_TARGETS) {
            assertFalse(
                    OalgoMixinPlugin.shouldApplyMixin(pair[0], pair[1], ignored -> false),
                    pair[1] + " -> " + pair[0]);
        }
        assertFalse(OalgoMixinPlugin.shouldApplyMixin(null, GATED_TARGETS[0][1], ignored -> true));
    }

    @Test
    void appliesOptionalMixinsOnlyForPresentTargets() {
        String onlySmallEngine = "com.drmangotea.tfmg.content.engines.types.AbstractSmallEngineBlockEntity";
        Set<String> present = Set.of(onlySmallEngine);
        for (String[] pair : GATED_TARGETS) {
            boolean expected = present.contains(pair[0]);
            assertEquals(
                    expected,
                    OalgoMixinPlugin.shouldApplyMixin(pair[0], pair[1], present::contains),
                    pair[1] + " -> " + pair[0]);
        }
    }

    @Test
    void appliesTheMoonlightMixinOnlyTogetherWithValkyrienSkies() {
        String target = "net.mehvahdjukaar.moonlight.api.misc.fake_level.FakeServerLevel";
        String marker = "org.valkyrienskies.mod.mixinducks.world.level.NoVSLevelDuck";
        String mixin = "com.oalgocraft.core.mixin.MoonlightFakeServerLevelMixin";

        assertTrue(OalgoMixinPlugin.shouldApplyMixin(target, mixin, Set.of(target, marker)::contains));
        assertFalse(OalgoMixinPlugin.shouldApplyMixin(target, mixin, Set.of(target)::contains));
        assertFalse(OalgoMixinPlugin.shouldApplyMixin(target, mixin, Set.of(marker)::contains));
    }

    @Test
    void alwaysAppliesNonGatedMixinsWithoutProbing() {
        AtomicInteger probes = new AtomicInteger();
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(
                "net.minecraft.server.packs.resources.MultiPackResourceManager",
                "com.oalgocraft.core.mixin.MultiPackResourceManagerMixin",
                t -> {
                    probes.incrementAndGet();
                    return false;
                }));
        assertTrue(OalgoMixinPlugin.shouldApplyMixin(
                "com.chaosthedude.explorerscompass.item.ExplorersCompassItem",
                "com.oalgocraft.core.mixin.ExplorersCompassListMixin",
                t -> {
                    probes.incrementAndGet();
                    return false;
                }));
        assertEquals(0, probes.get());
    }
}
