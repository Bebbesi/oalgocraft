package com.oalgocraft.client.adastra;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.logging.LogUtils;
import earth.terrarium.adastra.common.items.armor.JetSuitItem;
import it.unimi.dsi.fastutil.objects.ReferenceOpenHashSet;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.EntityModelSet;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.PlayerModelType;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.component.DyedItemColor;
import net.minecraft.world.item.equipment.Equippable;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModList;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;

/**
 * Draws the space suits of Ad Astra on players, armor stands and humanoid mobs. They have their own model with a visor
 * and a tank, and the visor is half transparent, so the armor layer of the game cannot draw them.
 */
public final class SpaceSuitLayer<S extends HumanoidRenderState, M extends HumanoidModel<S>> extends RenderLayer<S, M> {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final Map<Identifier, Identifier> TEXTURE_CACHE = new ConcurrentHashMap<>();
    private static volatile ReferenceOpenHashSet<Item> adAstraItems;

    private static boolean isAdAstraItem(Item item) {
        ReferenceOpenHashSet<Item> cached = adAstraItems;
        if (cached == null) {
            ReferenceOpenHashSet<Item> built = new ReferenceOpenHashSet<>();
            for (Item candidate : BuiltInRegistries.ITEM) {
                Identifier id = BuiltInRegistries.ITEM.getKey(candidate);
                if (id != null && "ad_astra".equals(id.getNamespace())) {
                    built.add(candidate);
                }
            }
            if (!built.isEmpty()) {
                adAstraItems = built;
            }
            cached = built;
        }
        return cached.contains(item);
    }

    private final EntityModelSet models;
    private final Map<Identifier, Map<EquipmentSlot, SpaceSuitModel<S>>> pieces = new HashMap<>();
    private final Set<Identifier> missingSuitLayers = new HashSet<>();

    private SpaceSuitLayer(RenderLayerParent<S, M> renderer, EntityModelSet models) {
        super(renderer);
        this.models = models;
    }

    public static void register(IEventBus modBus) {
        if (!ModList.get().isLoaded("ad_astra")) return;
        modBus.addListener(EntityRenderersEvent.AddLayers.class, SpaceSuitLayer::addLayers);
        NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, SpaceSuitLayer::tickJetSuit);
    }

    private static void addLayers(EntityRenderersEvent.AddLayers event) {
        for (PlayerModelType skin : event.getSkins()) {
            add(event.getPlayerRenderer(skin), event.getEntityModels());
            add(event.getMannequinRenderer(skin), event.getEntityModels());
        }
        for (EntityType<?> type : event.getEntityTypes()) {
            add(event.getRenderer(type), event.getEntityModels());
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void add(Object renderer, EntityModelSet models) {
        if (renderer instanceof LivingEntityRenderer living && living.getModel() instanceof HumanoidModel) {
            living.addLayer(new SpaceSuitLayer(living, models));
        }
    }

    @Override
    public void submit(PoseStack pose, SubmitNodeCollector collector, int light, S state, float yRot, float xRot) {
        this.submit(pose, collector, light, state, state.feetEquipment, EquipmentSlot.FEET);
        this.submit(pose, collector, light, state, state.legsEquipment, EquipmentSlot.LEGS);
        this.submit(pose, collector, light, state, state.chestEquipment, EquipmentSlot.CHEST);
        this.submit(pose, collector, light, state, state.headEquipment, EquipmentSlot.HEAD);
    }

    private void submit(PoseStack pose, SubmitNodeCollector collector, int light, S state, ItemStack stack,
                        EquipmentSlot slot) {
        if (stack.isEmpty() || !isAdAstraItem(stack.getItem())) return;
        Equippable equippable = stack.get(DataComponents.EQUIPPABLE);
        if (equippable == null || equippable.slot() != slot || equippable.assetId().isEmpty()) return;
        Identifier suit = equippable.assetId().get().identifier();
        if (this.missingSuitLayers.contains(suit)) return;
        SpaceSuitModel<S> model = this.getOrBakeModel(suit, slot);
        if (model == null) return;
        Identifier texture = TEXTURE_CACHE.computeIfAbsent(
                suit, id -> id.withPath(name -> "textures/entity/armor/" + name + ".png"));
        collector.order(1).submitModel(model, state, pose,
                model.renderType(texture), light,
                OverlayTexture.NO_OVERLAY, DyedItemColor.getOrDefault(stack, -1), null, state.outlineColor);
    }

    private SpaceSuitModel<S> getOrBakeModel(Identifier suit, EquipmentSlot slot) {
        Map<EquipmentSlot, SpaceSuitModel<S>> bySlot = this.pieces.get(suit);
        SpaceSuitModel<S> cached = bySlot != null ? bySlot.get(slot) : null;
        if (cached != null) {
            return cached;
        }
        try {
            SpaceSuitModel<S> built = new SpaceSuitModel<>(
                    this.models.bakeLayer(new ModelLayerLocation(suit, "main")), slot, this.getParentModel());
            if (bySlot == null) {
                bySlot = new EnumMap<>(EquipmentSlot.class);
                this.pieces.put(suit, bySlot);
            }
            bySlot.put(slot, built);
            return built;
        } catch (RuntimeException ex) {
            if (this.missingSuitLayers.add(suit)) {
                LOGGER.warn("[oalgocraft-client] Skipping missing/incompatible Ad Astra space suit model '{}': {}",
                        suit, ex.toString());
            }
            return null;
        }
    }

    /** The jet suit moves its wearer on the client, but items only tick on the server since 1.21.5. */
    private static void tickJetSuit(ClientTickEvent.Post event) {
        Minecraft game = Minecraft.getInstance();
        LocalPlayer player = game.player;
        if (player == null || game.isPaused()) return;
        ItemStack chest = player.getItemBySlot(EquipmentSlot.CHEST);
        if (chest.getItem() instanceof JetSuitItem suit) suit.inventoryTick(chest, player.level(), player, 0, false);
    }
}
