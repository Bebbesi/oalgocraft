package com.latexcraft.leash;

import com.latexcraft.ModIds;
import com.latexcraft.ModRegistries;
import com.latexcraft.block.TetherPostBlock;
import com.latexcraft.item.armor.ModArmorMaterials;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlot;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.attachment.AttachmentType;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;

import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Registry and event wiring for the collar &amp; leash module ({@code com.latexcraft.leash}).
 * <p>
 * Safe on both dedicated servers and clients (zero client-class imports).
 */
public final class LeashRegistry {

    private static final AtomicBoolean GAME_EVENTS_REGISTERED = new AtomicBoolean(false);

    public static final DeferredItem<LatexCollarItem> LATEX_COLLAR =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_COLLAR,
                    props -> new LatexCollarItem(props, false),
                    props -> props
                            .stacksTo(1)
                            .durability(LatexCollarItem.STANDARD_DURABILITY)
                            .enchantable(ModArmorMaterials.LATEX_ENCHANTABILITY)
                            .repairable(ModArmorMaterials.REPAIRS_LATEX_ARMOR)
                            .equippable(EquipmentSlot.HEAD)
            );

    public static final DeferredItem<LatexCollarItem> REINFORCED_COLLAR =
            ModRegistries.ITEMS.registerItem(
                    ModIds.REINFORCED_COLLAR,
                    props -> new LatexCollarItem(props, true),
                    props -> props
                            .stacksTo(1)
                            .durability(LatexCollarItem.REINFORCED_DURABILITY)
                            .enchantable(ModArmorMaterials.RUBBER_STEEL_ENCHANTABILITY)
                            .repairable(ModArmorMaterials.REPAIRS_RUBBER_STEEL_ARMOR)
                            .equippable(EquipmentSlot.HEAD)
            );

    public static final DeferredItem<LatexLeashItem> LATEX_LEASH =
            ModRegistries.ITEMS.registerItem(
                    ModIds.LATEX_LEASH,
                    LatexLeashItem::new,
                    props -> props.stacksTo(1)
            );

    public static final DeferredHolder<AttachmentType<?>, AttachmentType<LeashAttachment>> LEASH_DATA =
            ModRegistries.ATTACHMENT_TYPES.register(
                    ModIds.ATTACHMENT_LEASH_STATE,
                    () -> AttachmentType.builder(() -> LeashAttachment.EMPTY)
                            .serialize(LeashAttachment.MAP_CODEC)
                            .copyOnDeath()
                            .copyHandler((attachment, holder, provider) -> attachment.copyPreservingConsentOnly())
                            .build()
            );

    private LeashRegistry() {
    }

    /**
     * Triggers static item &amp; attachment registrations and attaches server/game-bus leash handlers.
     * Idempotent: safe to call from {@code ModRegistries.registerAll(IEventBus)}.
     */
    public static void init() {
        if (GAME_EVENTS_REGISTERED.compareAndSet(false, true)) {
            IEventBus gameBus = NeoForge.EVENT_BUS;
            gameBus.addListener(LeashTickHandler::onEntityTick);
            gameBus.addListener(LeashTickHandler::onLivingDeath);
            gameBus.addListener(LeashTickHandler::onPlayerLoggedOut);
            gameBus.addListener(LeashTickHandler::onPlayerChangedDimension);
            gameBus.addListener(LeashTickHandler::onStartTracking);
            gameBus.addListener(LeashTickHandler::onEntityInteractEvent);
            gameBus.addListener(LeashTickHandler::onRightClickBlockEvent);
            gameBus.addListener(LeashTickHandler::onRegisterCommands);
            gameBus.addListener(LeashTickHandler::onEntityTravelToDimension);
            gameBus.addListener(LeashTickHandler::onEntityLeaveLevel);
            gameBus.addListener(LeashTickHandler::onServerStopped);

            // Wire TetherPostBlock empty-hand detach & instant block-break detach hooks.
            TetherPostBlock.setRemovedHandler(LeashTickHandler::onTetherPostRemoved);
            TetherPostBlock.setInteractHandler((state, level, pos, player, hand, heldStack, hitResult) -> {
                if (!heldStack.isEmpty()) {
                    return InteractionResult.PASS;
                }
                return LeashTickHandler.handleTetherBlockInteract(player, level, pos, heldStack, hand);
            });
        }
    }

    /**
     * Mod-bus payload registration hook for {@link RegisterPayloadHandlersEvent}.
     */
    public static void registerPayloads(RegisterPayloadHandlersEvent event) {
        LeashNetwork.registerPayloads(event);
    }
}
