package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import earth.terrarium.adastra.common.blockentities.GlobeBlockEntity;
import earth.terrarium.adastra.common.blockentities.machines.GravityNormalizerBlockEntity;
import earth.terrarium.adastra.common.blockentities.machines.OxygenDistributorBlockEntity;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.util.Mth;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.AttachFace;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.joml.Quaternionf;
import org.jspecify.annotations.Nullable;

/** The turning part of a block. The rest of the block is a normal block model. */
abstract class MachineTopRenderer<T extends BlockEntity> implements BlockEntityRenderer<T, PartsState> {
    @Override
    public PartsState createRenderState() {
        return new PartsState();
    }

    @Override
    public void extractRenderState(T entity, PartsState state, float partialTick, Vec3 camera,
                                   ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
        BlockEntityRenderer.super.extractRenderState(entity, state, partialTick, camera, breaking);
        state.block = entity.getBlockState();
    }

    /** Turns the part to the side of the block that the machine is attached to. */
    static void attach(BlockState block, PoseStack pose) {
        AttachFace face = block.getValue(BlockStateProperties.ATTACH_FACE);
        Direction direction = block.getValue(BlockStateProperties.HORIZONTAL_FACING);
        if (face == AttachFace.CEILING) {
            pose.translate(0, 1, 1);
            pose.rotateDegrees(Axis.XP, 180);
        } else if (face == AttachFace.WALL) {
            float turn = switch (direction) {
                case SOUTH -> 180;
                case WEST -> 90;
                case EAST -> 270;
                default -> 0;
            };
            pose.translate(direction == Direction.SOUTH || direction == Direction.WEST ? 1 : 0, 0,
                    direction == Direction.NORTH || direction == Direction.WEST ? 1 : 0);
            pose.rotateDegrees(Axis.YP, turn);
            pose.rotateDegrees(Axis.XP, -90);
        }
    }

    static void turn(PoseStack pose, float degrees) {
        pose.translate(0.5F, 0, 0.5F);
        pose.rotateDegrees(Axis.YP, degrees);
        pose.translate(-0.5F, 0, -0.5F);
    }

    static final class Globe extends MachineTopRenderer<GlobeBlockEntity> {
        private static final ConcurrentHashMap<Block, String> CUBE_PART_NAMES = new ConcurrentHashMap<>();

        @Override
        public void extractRenderState(GlobeBlockEntity globe, PartsState state, float partialTick, Vec3 camera,
                                       ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
            super.extractRenderState(globe, state, partialTick, camera, breaking);
            state.movement = Mth.lerp(partialTick, globe.lastYRot(), globe.yRot());
            String cubeName = CUBE_PART_NAMES.computeIfAbsent(
                    state.block.getBlock(),
                    block -> BuiltInRegistries.BLOCK.getKey(block).getPath() + "_cube");
            state.parts = AdAstraModels.parts(cubeName);
        }

        @Override
        public void submit(PartsState state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
            pose.pushPose();
            turn(pose, -state.movement);
            AdAstraModels.submit(state.parts, pose, collector, state.lightCoords);
            pose.popPose();
        }
    }

    static final class OxygenDistributor extends MachineTopRenderer<OxygenDistributorBlockEntity> {
        @Override
        public void extractRenderState(OxygenDistributorBlockEntity machine, PartsState state, float partialTick,
                                       Vec3 camera, ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
            super.extractRenderState(machine, state, partialTick, camera, breaking);
            state.movement = Mth.lerp(partialTick, machine.lastYRot(), machine.yRot());
            state.parts = AdAstraModels.parts("oxygen_distributor_top");
        }

        @Override
        public void submit(PartsState state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
            pose.pushPose();
            attach(state.block, pose);
            turn(pose, -state.movement);
            AdAstraModels.submit(state.parts, pose, collector, state.lightCoords);
            pose.popPose();
        }
    }

    static final class GravityNormalizer extends MachineTopRenderer<GravityNormalizerBlockEntity> {
        private static final Quaternionf TILT = new Quaternionf().setAngleAxis(Mth.PI / 3, Mth.SQRT_OF_TWO / 2, 0,
                Mth.SQRT_OF_TWO / 2);
        private static final float SPIN_RAD_PER_DEG = Mth.DEG_TO_RAD / 1.2F;
        private static final ThreadLocal<Quaternionf> SPIN = ThreadLocal.withInitial(Quaternionf::new);

        @Override
        public void extractRenderState(GravityNormalizerBlockEntity machine, PartsState state, float partialTick,
                                       Vec3 camera, ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
            super.extractRenderState(machine, state, partialTick, camera, breaking);
            state.movement = Mth.lerp(partialTick, machine.lastAnimation(), machine.animation());
            state.parts = AdAstraModels.parts("gravity_normalizer_top");
            state.moreParts = AdAstraModels.parts("gravity_normalizer_toe");
        }

        @Override
        public void submit(PartsState state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
            pose.pushPose();
            attach(state.block, pose);

            pose.pushPose();
            pose.translate(0.5F, 0.7F, 0.5F);
            pose.rotateDegrees(Axis.XP, state.movement);
            pose.rotateDegrees(Axis.YP, state.movement);
            pose.rotateDegrees(Axis.ZP, state.movement);
            Quaternionf spin = SPIN.get().rotationY(state.movement * SPIN_RAD_PER_DEG);
            pose.rotate(spin);
            pose.rotate(TILT);
            pose.rotate(TILT);
            pose.rotate(spin);
            pose.rotate(TILT);
            pose.rotate(spin);
            pose.translate(-0.5F, -0.7F, -0.5F);
            AdAstraModels.submit(state.parts, pose, collector, state.lightCoords);
            pose.popPose();

            for (int i = 0; i < 4; i++) {
                pose.pushPose();
                turn(pose, 90 * i);
                pose.translate(0.27F, 0.27F, 0.27F);
                pose.rotateDegrees(Axis.XP, Mth.sin(state.movement / 50 + i) * 10);
                pose.translate(-0.27F, -0.27F, -0.27F);
                AdAstraModels.submit(state.moreParts, pose, collector, state.lightCoords);
                pose.popPose();
            }
            pose.popPose();
        }

        @Override
        public AABB getRenderBoundingBox(GravityNormalizerBlockEntity machine) {
            return new AABB(machine.getBlockPos()).inflate(1);
        }
    }
}
