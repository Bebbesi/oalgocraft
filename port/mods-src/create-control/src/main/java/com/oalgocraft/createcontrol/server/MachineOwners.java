package com.oalgocraft.createcontrol.server;

import com.oalgocraft.createcontrol.CreateControl;
import com.oalgocraft.createcontrol.mixin.AdvancementBehaviourAccessor;
import com.oalgocraft.createcontrol.mixin.ControlledContraptionEntityAccessor;
import com.simibubi.create.content.contraptions.AbstractContraptionEntity;
import com.simibubi.create.content.contraptions.Contraption;
import com.simibubi.create.content.contraptions.ControlledContraptionEntity;
import com.simibubi.create.foundation.advancement.AdvancementBehaviour;
import com.simibubi.create.foundation.blockEntity.SmartBlockEntity;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplate;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.neoforge.attachment.AttachmentHolder;
import net.neoforged.neoforge.common.UsernameCache;
import net.neoforged.neoforge.event.level.BlockEvent;
import org.jetbrains.annotations.Nullable;

/** Remembers and finds the name of the player who placed a machine. An empty name means unknown. */
public final class MachineOwners {
    /** Set only on the server thread while a player uses a block item. */
    private static final ThreadLocal<String> PLACER = new ThreadLocal<>();

    private MachineOwners() {
    }

    /** @return the previous placer, to restore afterwards */
    @Nullable
    public static String setPlacer(@Nullable String name) {
        String previous = PLACER.get();
        if (name == null) {
            if (previous != null) {
                PLACER.remove();
            }
        } else {
            PLACER.set(name);
        }
        return previous;
    }

    public static void onBlockEntityAdded(BlockEntity blockEntity) {
        String placer = PLACER.get();
        if (placer != null) {
            record(blockEntity, placer);
        }
    }

    /** Also covers placers that do not click as a player does, such as a deployer, which carries its owner's name. */
    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onPlace(BlockEvent.EntityPlaceEvent event) {
        if (event.getEntity() instanceof Player player && !event.getLevel().isClientSide()) {
            BlockEntity blockEntity = event.getLevel().getBlockEntity(event.getPos());
            if (blockEntity != null) {
                record(blockEntity, player.getGameProfile().name());
            }
        }
    }

    private static void record(BlockEntity blockEntity, String name) {
        if (blockEntity.hasLevel() && !blockEntity.getLevel().isClientSide() && !blockEntity.hasData(CreateControl.OWNER)
                && MachineScanner.isCreateMachine(blockEntity)) {
            blockEntity.setData(CreateControl.OWNER, name);
            blockEntity.setChanged();
        }
    }

    public static String ownerOf(BlockEntity blockEntity) {
        if (blockEntity.hasData(CreateControl.OWNER)) {
            return blockEntity.getData(CreateControl.OWNER);
        }
        if (blockEntity instanceof SmartBlockEntity smart
                && (Object) smart.getBehaviour(AdvancementBehaviour.TYPE) instanceof AdvancementBehaviourAccessor behaviour) {
            return nameOf(behaviour.createControl$getPlayerId());
        }
        return "";
    }

    /** Owner of the bearing, piston or pulley that moves it, else of most of its blocks. */
    public static String ownerOf(AbstractContraptionEntity entity) {
        if (entity instanceof ControlledContraptionEntity) {
            BlockPos controller = ((ControlledContraptionEntityAccessor) entity).createControl$getControllerPos();
            if (controller != null && entity.level().isLoaded(controller)) {
                BlockEntity blockEntity = entity.level().getBlockEntity(controller);
                String owner = blockEntity == null ? "" : ownerOf(blockEntity);
                if (!owner.isEmpty()) {
                    return owner;
                }
            }
        }
        Contraption contraption = entity.getContraption();
        if (contraption == null) {
            return "";
        }
        Map<String, Integer> votes = new HashMap<>();
        for (StructureTemplate.StructureBlockInfo block : contraption.getBlocks().values()) {
            String owner = savedOwner(block.nbt());
            if (!owner.isEmpty()) {
                votes.merge(owner, 1, Integer::sum);
            }
        }
        return votes.isEmpty() ? "" : Collections.max(votes.entrySet(), Map.Entry.comparingByValue()).getKey();
    }

    static String savedOwner(@Nullable CompoundTag blockEntityTag) {
        return blockEntityTag == null ? "" : blockEntityTag.getCompoundOrEmpty(AttachmentHolder.ATTACHMENTS_NBT_KEY)
                .getCompoundOrEmpty(CreateControl.MOD_ID + ":owner").getStringOr("name", "");
    }

    /** Create itself stores UUIDs; they are only turned into a name to show. */
    public static String nameOf(@Nullable UUID uuid) {
        String name = uuid == null ? null : UsernameCache.getLastKnownUsername(uuid);
        return name == null ? "" : name;
    }
}
