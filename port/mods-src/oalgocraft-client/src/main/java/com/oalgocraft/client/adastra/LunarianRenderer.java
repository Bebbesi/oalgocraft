package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import java.util.Map;
import java.util.Optional;
import net.minecraft.client.model.npc.VillagerModel;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.VillagerRenderer;
import net.minecraft.client.renderer.entity.layers.CrossedArmsItemLayer;
import net.minecraft.client.renderer.entity.layers.CustomHeadLayer;
import net.minecraft.client.renderer.entity.state.HoldingEntityRenderState;
import net.minecraft.client.renderer.entity.state.VillagerRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.npc.villager.AbstractVillager;
import net.minecraft.world.entity.npc.villager.Villager;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import org.jspecify.annotations.Nullable;

/** Lunarians have the model of a villager, with one texture for each profession. */
final class LunarianRenderer<T extends AbstractVillager> extends MobRenderer<T, VillagerRenderState, VillagerModel> {
    private static final Identifier DEFAULT_TEXTURE = texture("lunarian");
    private static final Map<String, Identifier> PROFESSION_TEXTURES = Map.ofEntries(
            Map.entry("armorer", texture("armorer_lunarian")),
            Map.entry("butcher", texture("butcher_lunarian")),
            Map.entry("cartographer", texture("cartographer_lunarian")),
            Map.entry("cleric", texture("cleric_lunarian")),
            Map.entry("farmer", texture("farmer_lunarian")),
            Map.entry("fisherman", texture("fisherman_lunarian")),
            Map.entry("fletcher", texture("fletcher_lunarian")),
            Map.entry("leatherworker", texture("leatherworker_lunarian")),
            Map.entry("librarian", texture("librarian_lunarian")),
            Map.entry("mason", texture("mason_lunarian")),
            Map.entry("shepherd", texture("shepherd_lunarian")),
            Map.entry("toolsmith", texture("toolsmith_lunarian")),
            Map.entry("weaponsmith", texture("weaponsmith_lunarian")));

    private final @Nullable Identifier texture;

    LunarianRenderer(EntityRendererProvider.Context context, @Nullable String texture) {
        super(context, new VillagerModel(context.bakeLayer(VehicleRenderer.layer("lunarian"))), 0.5F);
        this.texture = texture == null ? null : texture(texture);
        this.addLayer(new CustomHeadLayer<>(this, context.getModelSet(), context.getPlayerSkinRenderCache(),
                VillagerRenderer.CUSTOM_HEAD_TRANSFORMS));
        this.addLayer(new CrossedArmsItemLayer<>(this));
    }

    private static Identifier texture(String name) {
        return Identifier.fromNamespaceAndPath("ad_astra", "textures/entity/mob/lunarian/" + name + ".png");
    }

    @Override
    public VillagerRenderState createRenderState() {
        return new VillagerRenderState();
    }

    @Override
    public void extractRenderState(T entity, VillagerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        HoldingEntityRenderState.extractHoldingEntityRenderState(entity, state, this.itemModelResolver);
        state.isUnhappy = entity.getUnhappyCounter() > 0;
        state.villagerData = entity instanceof Villager villager ? villager.getVillagerData() : null;
    }

    @Override
    public Identifier getTextureLocation(VillagerRenderState state) {
        if (this.texture != null) return this.texture;
        if (state.villagerData == null) return DEFAULT_TEXTURE;
        Optional<ResourceKey<VillagerProfession>> key = state.villagerData.profession().unwrapKey();
        if (key.isEmpty()) return DEFAULT_TEXTURE;
        Identifier id = key.get().identifier();
        if (!"minecraft".equals(id.getNamespace())) return DEFAULT_TEXTURE;
        return PROFESSION_TEXTURES.getOrDefault(id.getPath(), DEFAULT_TEXTURE);
    }

    @Override
    protected void scale(VillagerRenderState state, PoseStack pose) {
        float scale = state.isBaby ? 0.46875F : 0.9375F;
        pose.scale(scale, scale, scale);
    }

    @Override
    protected float getShadowRadius(VillagerRenderState state) {
        return super.getShadowRadius(state) * (state.isBaby ? 0.5F : 1);
    }
}
