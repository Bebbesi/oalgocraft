package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderer;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.feature.ModelFeatureRenderer;
import net.minecraft.client.renderer.item.ItemModelResolver;
import net.minecraft.client.renderer.item.ItemStackRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.util.Mth;
import net.minecraft.world.Container;
import net.minecraft.world.item.ItemDisplayContext;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;
import org.jspecify.annotations.Nullable;

/** The item that floats above a working energizer. */
final class EnergizerRenderer implements BlockEntityRenderer<BlockEntity, EnergizerRenderer.State> {
    static final class State extends BlockEntityRenderState {
        final ItemStackRenderState item = new ItemStackRenderState();
        float time;
    }

    private final ItemModelResolver items;

    EnergizerRenderer(BlockEntityRendererProvider.Context context) {
        this.items = context.itemModelResolver();
    }

    @Override
    public State createRenderState() {
        return new State();
    }

    @Override
    public void extractRenderState(BlockEntity machine, State state, float partialTick, Vec3 camera,
                                   ModelFeatureRenderer.@Nullable CrumblingOverlay breaking) {
        BlockEntityRenderer.super.extractRenderState(machine, state, partialTick, camera, breaking);
        boolean working = machine.getBlockState().getValueOrElse(BlockStateProperties.LIT, false);
        ItemStack stack = working && machine instanceof Container container ? container.getItem(0) : ItemStack.EMPTY;
        this.items.updateForTopItem(state.item, stack, ItemDisplayContext.GROUND, machine.getLevel(), null, 0);
        state.time = machine.getLevel() == null ? 0 : machine.getLevel().getGameTime() % 36000 + partialTick;
    }

    @Override
    public void submit(State state, PoseStack pose, SubmitNodeCollector collector, CameraRenderState camera) {
        if (state.item.isEmpty()) return;
        pose.pushPose();
        pose.translate(0.5F, 1.6F + Mth.sin(state.time / 8) / 8, 0.5F);
        pose.rotateDegrees(Axis.YP, state.time * 4);
        state.item.submit(pose, collector, state.lightCoords, OverlayTexture.NO_OVERLAY, 0);
        pose.popPose();
    }

    @Override
    public AABB getRenderBoundingBox(BlockEntity machine) {
        return new AABB(machine.getBlockPos()).expandTowards(0, 1.5, 0);
    }
}
