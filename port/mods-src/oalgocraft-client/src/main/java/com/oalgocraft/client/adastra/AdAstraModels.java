package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.Sheets;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.block.BlockModelRenderState;
import net.minecraft.client.renderer.block.BlockStateModelSet;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.renderer.block.dispatch.BlockStateModelPart;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.resources.model.ModelManager;
import net.minecraft.resources.Identifier;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.state.BlockState;
import net.neoforged.neoforge.client.event.ModelEvent;
import net.neoforged.neoforge.client.model.standalone.SimpleUnbakedStandaloneModel;
import net.neoforged.neoforge.client.model.standalone.StandaloneModelKey;
import org.jspecify.annotations.Nullable;

/** Models of the moving parts of Ad Astra blocks. No block state uses them, so the game has to be told to load them. */
public final class AdAstraModels {
    private static final int MAX_CACHED_MODELS = 256;
    private static final Map<String, StandaloneModelKey<BlockStateModel>> KEYS = new HashMap<>();
    private static final IdentityHashMap<BlockStateModel, List<BlockStateModelPart>> PARTS_CACHE = new IdentityHashMap<>();
    private static @Nullable WeakReference<BlockStateModelSet> cachedModelSetRef;

    static {
        for (String name : List.of("earth_globe_cube", "moon_globe_cube", "mars_globe_cube", "mercury_globe_cube",
                "venus_globe_cube", "glacio_globe_cube", "airlock_flipped", "reinforced_door_flipped",
                "oxygen_distributor_top", "gravity_normalizer_top", "gravity_normalizer_toe")) {
            KEYS.put(name, new StandaloneModelKey<>(() -> "ad_astra:block/" + name));
        }
    }

    private AdAstraModels() {}

    public static void register(ModelEvent.RegisterStandalone event) {
        KEYS.forEach((name, key) -> event.register(key, SimpleUnbakedStandaloneModel.blockStateModel(
                Identifier.fromNamespaceAndPath("ad_astra", "block/" + name))));
    }

    /** {@return the parts of a model in {@code ad_astra:block/}, empty if it is missing} */
    static List<BlockStateModelPart> parts(String name) {
        StandaloneModelKey<BlockStateModel> key = KEYS.get(name);
        if (key == null) return List.of();
        ModelManager mm = Minecraft.getInstance().getModelManager();
        return parts(mm.getBlockStateModelSet(), mm.getStandaloneModel(key));
    }

    static List<BlockStateModelPart> parts(BlockState state) {
        BlockStateModelSet modelSet = Minecraft.getInstance().getModelManager().getBlockStateModelSet();
        return parts(modelSet, modelSet.get(state));
    }

    private static List<BlockStateModelPart> parts(BlockStateModelSet modelSet, @Nullable BlockStateModel model) {
        if (model == null) return List.of();
        BlockStateModelSet cachedSet = cachedModelSetRef != null ? cachedModelSetRef.get() : null;
        if (cachedSet != modelSet) {
            PARTS_CACHE.clear();
            cachedModelSetRef = new WeakReference<>(modelSet);
        }
        List<BlockStateModelPart> cached = PARTS_CACHE.get(model);
        if (cached != null) return cached;
        List<BlockStateModelPart> collected = new ArrayList<>();
        model.collectParts(RandomSource.create(42), collected);
        List<BlockStateModelPart> result = collected.isEmpty() ? List.of() : List.copyOf(collected);
        if (PARTS_CACHE.size() < MAX_CACHED_MODELS) {
            PARTS_CACHE.put(model, result);
        }
        return result;
    }

    static void submit(List<BlockStateModelPart> parts, PoseStack pose, SubmitNodeCollector collector, int light) {
        if (parts.isEmpty()) return;
        collector.submitBlockModel(pose, Sheets.cutoutBlockItemSheet(), parts, BlockModelRenderState.EMPTY_TINTS, light,
                OverlayTexture.NO_OVERLAY, 0);
    }
}
