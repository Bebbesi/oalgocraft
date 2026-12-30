package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import com.mojang.logging.LogUtils;
import com.mojang.math.Axis;
import earth.terrarium.adastra.common.blockentities.flag.FlagBlockEntity;
import earth.terrarium.adastra.common.blockentities.flag.content.FlagContent;
import earth.terrarium.adastra.common.blockentities.flag.content.ImageContent;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.object.skull.SkullModelBase;
import net.minecraft.client.renderer.PlayerSkinRenderCache;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.blockentity.SkullBlockRenderer;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.ExternalTextureProvider;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.client.renderer.texture.TextureResources;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.SkullBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jspecify.annotations.Nullable;
import org.slf4j.Logger;

/**
 * A flag with the head of its owner or an image. An image from a link is not downloaded: such a flag shows the head.
 */
final class FlagRenderer implements BlockEntityRenderer<FlagBlockEntity, FlagRenderer.State> {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final int MAX_CACHED_IMAGES = 256;
    private static final Map<Identifier, Boolean> IMAGES = new HashMap<>();
    private static @Nullable Property<?> cachedFacingProperty;

    static final class State extends PartsState {
        boolean lower;
        @Nullable RenderType head;
        @Nullable RenderType image;
    }

    private final PlayerSkinRenderCache skins;
    private final SkullModelBase skull;

    FlagRenderer(BlockEntityRendererProvider.Context context) {
        this.skins = context.playerSkinRenderCache();
        this.skull = SkullBlockRenderer.createModel(context.entityModelSet(), SkullBlock.Types.PLAYER);
    }

    @Override
    public State createRenderState() {
        return new State();
    }

    @Override
    public void extractRenderState(FlagBlockEntity flag, State state, float partialTick, Vec3 camera,
                                   ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
        BlockEntityRenderer.super.extractRenderState(flag, state, partialTick, camera, breaking);
        state.block = flag.getBlockState();
        state.lower = state.block.getValueOrElse(BlockStateProperties.DOUBLE_BLOCK_HALF, DoubleBlockHalf.LOWER)
                == DoubleBlockHalf.LOWER;
        state.head = null;
        state.image = null;
        if (state.lower) {
            state.parts = AdAstraModels.parts(state.block);
        } else if (flag.getContent() instanceof ImageContent image && load(image)) {
            state.image = RenderTypes.entitySolid(((FlagContent) image).toTexture());
        } else if (flag.getOwner() != null) {
            state.head = this.skins.getOrDefault(flag.getOwner()).renderType();
        }
    }

    private static boolean load(ImageContent image) {
        Identifier id = image.toTexture();
        if (id == null) return false;
        Boolean cached = IMAGES.get(id);
        if (cached != null) return cached;
        if (IMAGES.size() >= MAX_CACHED_IMAGES) {
            return false;
        }
        byte[] data = image.data();
        if (data == null || data.length == 0) {
            IMAGES.put(id, Boolean.FALSE);
            return false;
        }
        boolean ok;
        try (NativeImage pixels = NativeImage.read(data)) {
            Minecraft.getInstance().getTextureManager().registerProvider(id,
                    new ExternalTextureProvider(TextureResources.from2dImage(id::toString, pixels)));
            ok = true;
        } catch (Exception e) {
            LOGGER.warn("Cannot read the image of a flag: {}", e.toString());
            ok = false;
        }
        IMAGES.put(id, ok);
        return ok;
    }

    /** Releases all external flag textures registered with {@link net.minecraft.client.renderer.texture.TextureManager} on world leave. */
    static void releaseCachedTextures() {
        cachedFacingProperty = null;
        if (IMAGES.isEmpty()) {
            return;
        }
        List<Identifier> toRelease = new ArrayList<>();
        for (Map.Entry<Identifier, Boolean> entry : IMAGES.entrySet()) {
            if (Boolean.TRUE.equals(entry.getValue()) && entry.getKey() != null) {
                toRelease.add(entry.getKey());
            }
        }
        IMAGES.clear();
        if (toRelease.isEmpty()) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.getTextureManager() == null) {
            return;
        }
        var textures = mc.getTextureManager();
        for (int i = 0, n = toRelease.size(); i < n; i++) {
            textures.release(toRelease.get(i));
        }
    }

    @Override
    public void submit(State state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
        pose.pushPose();
        pose.translate(0.5F, 0.5F, 0.5F);
        pose.rotateDegrees(Axis.YP, degrees(state.block));
        pose.translate(-0.5F, 0, -0.5F);
        if (state.lower) {
            AdAstraModels.submit(state.parts, pose, collector, state.lightCoords);
        } else if (state.image != null) {
            pose.translate(0.5F, 0, 0.5F);
            pose.rotateDegrees(Axis.XP, 180);
            pose.translate(-0.5F, 0, -0.5F);
            pose.scale(1 + 5.8F / 16, 1, 1);
            pose.translate(-11 / 16F, -15 / 16F, 0.495F);
            submitImage(state, pose, collector);
            turnAround(pose, 0.99F);
            submitImage(state, pose, collector);
        } else if (state.head != null) {
            pose.translate(-0.75F, 0.19F, 0.495F);
            pose.scale(1, 1, 0.1F / 16);
            submitHead(state, pose, collector);
            turnAround(pose, -1);
            submitHead(state, pose, collector);
        }
        pose.popPose();
    }

    /** The property is a class of Ad Astra with eight directions, for example {@code north_east}. */
    private static float degrees(BlockState block) {
        Property<?> cached = cachedFacingProperty;
        if (cached != null && block.hasProperty(cached)) {
            return degrees(block, cached);
        }
        for (Property<?> property : block.getProperties()) {
            if (property.getName().equals("facing")) {
                cachedFacingProperty = property;
                return degrees(block, property);
            }
        }
        return 0;
    }

    private static <V extends Comparable<V>> float degrees(BlockState block, Property<V> property) {
        return switch (property.getName(block.getValue(property))) {
            case "north_west" -> 45;
            case "west" -> 90;
            case "south_west" -> 135;
            case "south" -> 180;
            case "south_east" -> 225;
            case "east" -> 270;
            case "north_east" -> 315;
            default -> 0;
        };
    }

    private static void turnAround(PoseStack pose, float z) {
        pose.translate(0.5F, 0, 0.5F);
        pose.rotateDegrees(Axis.YP, 180);
        pose.translate(-0.5F, 0, z - 0.5F);
    }

    private void submitHead(State state, PoseStack pose, SubmitNodeCollector collector) {
        pose.pushPose();
        pose.translate(0.5F, 0, 0.5F);
        pose.scale(-1, -1, 1);
        SkullBlockRenderer.submitSkull(0, pose, collector, state.lightCoords, this.skull, state.head, 0, null);
        pose.popPose();
    }

    private static void submitImage(State state, PoseStack pose, SubmitNodeCollector collector) {
        int light = state.lightCoords;
        collector.submitCustomGeometry(pose, state.image, (last, consumer) -> {
            corner(last, consumer, 0, 0, light);
            corner(last, consumer, 0, 1, light);
            corner(last, consumer, 1, 1, light);
            corner(last, consumer, 1, 0, light);
        });
    }

    private static void corner(PoseStack.Pose pose, VertexConsumer consumer, float x, float y, int light) {
        consumer.addVertex(pose, x, y, 0).setColor(-1).setUv(x, y).setOverlay(OverlayTexture.NO_OVERLAY).setLight(light)
                .setNormal(pose, 0, 0, -1);
    }

    @Override
    public AABB getRenderBoundingBox(FlagBlockEntity flag) {
        return new AABB(flag.getBlockPos()).inflate(1);
    }
}
