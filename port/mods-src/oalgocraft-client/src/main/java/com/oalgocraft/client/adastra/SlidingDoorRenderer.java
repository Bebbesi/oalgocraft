package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import earth.terrarium.adastra.common.blockentities.SlidingDoorBlockEntity;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.util.Mth;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jspecify.annotations.Nullable;

/** Both halves of a sliding door. The transformations are the ones of the 1.21.1 mod. */
final class SlidingDoorRenderer implements BlockEntityRenderer<SlidingDoorBlockEntity, SlidingDoorRenderer.State> {
    private record DoorMeta(String flippedName, boolean reinforced, boolean flipped) {}

    private static final ConcurrentHashMap<Block, DoorMeta> DOOR_META = new ConcurrentHashMap<>();

    static final class State extends PartsState {
        boolean reinforced;
        boolean flipped;
    }

    @Override
    public State createRenderState() {
        return new State();
    }

    @Override
    public void extractRenderState(SlidingDoorBlockEntity door, State state, float partialTick, Vec3 camera,
                                   ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
        BlockEntityRenderer.super.extractRenderState(door, state, partialTick, camera, breaking);
        state.block = door.getBlockState();
        state.movement = Mth.lerp(partialTick, door.lastSlideTicks(), door.slideTicks()) / 81F;
        DoorMeta meta = DOOR_META.computeIfAbsent(state.block.getBlock(), block -> {
            String name = BuiltInRegistries.BLOCK.getKey(block).getPath();
            boolean reinforced = name.equals("reinforced_door");
            boolean flipped = reinforced || name.equals("airlock");
            return new DoorMeta(flipped ? name + "_flipped" : null, reinforced, flipped);
        });
        state.reinforced = meta.reinforced;
        state.flipped = meta.flipped;
        state.parts = AdAstraModels.parts(state.block);
        state.moreParts = meta.flipped ? AdAstraModels.parts(meta.flippedName) : state.parts;
    }

    @Override
    public void submit(State state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
        Direction direction = state.block.getValue(BlockStateProperties.HORIZONTAL_FACING);
        pose.pushPose();
        pose.translate(0.5F, 1, 0.5F);
        pose.rotateDegrees(Axis.YP, direction.toYRot());
        pose.translate(-0.5F, 0, -0.5F);
        pose.translate(state.movement, 0, 0.0625F);
        if (direction.getAxis() == Direction.Axis.Z) {
            pose.translate(0, 0, state.reinforced ? 0.375F : 0.6875F);
        }
        AdAstraModels.submit(state.parts, pose, collector, state.lightCoords);

        pose.translate(-2 * state.movement, 0, 0);
        if (state.flipped) {
            pose.translate(-1.25F, 0, 0);
        } else {
            pose.translate(0.5F, 0, 0.5F);
            pose.rotateDegrees(Axis.YP, 180);
            pose.translate(-0.5F, 0, 0.3125F);
        }
        AdAstraModels.submit(state.moreParts, pose, collector, state.lightCoords);
        pose.popPose();
    }

    @Override
    public AABB getRenderBoundingBox(SlidingDoorBlockEntity door) {
        return new AABB(door.getBlockPos()).inflate(3);
    }
}
