package com.latexcraft.multiplayer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.ModDataComponents;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.leash.LeashAttachment;
import com.latexcraft.leash.LeashConsentData;
import com.latexcraft.leash.LeashPhysics;
import com.latexcraft.machine.VulcanizerLogic;
import com.mojang.serialization.DataResult;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import org.junit.jupiter.api.Test;

/**
 * NBT save/load roundtrip, missing-tag, and corrupt-tag resilience tests for:
 * <ul>
 *   <li>{@code LeashAttachment} / {@code LeashConsentData} (entity &amp; TetherPost persistence via {@link CompoundTag} + {@link NbtOps})</li>
 *   <li>{@code LatexTapBlockEntity} ({@link FluidMath} tick-counter &amp; buffer sanitization + chunk-boundary guard)</li>
 *   <li>{@code LatexVatBlockEntity} ({@link FluidMath} vat clamping &amp; missing/non-latex tank reset)</li>
 *   <li>{@code VulcanizerBlockEntity} ({@link VulcanizerLogic} 16-bit counter/fluid/energy clamping &amp; missing/non-latex reset)</li>
 * </ul>
 */
class BlockEntityNbtRoundtripSafetyTest {

    private static final Path PROJECT_ROOT = DedicatedServerSideSafetyTest.findProjectRoot();
    private static final Path TAP_BE_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "fluid", "LatexTapBlockEntity.java"));
    private static final Path VAT_BE_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "fluid", "LatexVatBlockEntity.java"));
    private static final Path VULCANIZER_BE_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "machine", "VulcanizerBlockEntity.java"));
    private static final Path TETHER_POST_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "block", "TetherPostBlock.java"));

    @Test
    void leashAttachmentNbtRoundtripsCleanlyForEmptyHolderAndTetherStates() {
        UUID friend = UUID.fromString("aaaaaaaa-1111-4222-8333-bbbbbbbbbbbb");
        UUID holder = UUID.fromString("cccccccc-4444-4555-8666-dddddddddddd");
        BlockPos tetherPos = new BlockPos(-512, -32, 1024);

        LeashConsentData consent = LeashConsentData.EMPTY.allow().trust(friend).trust(holder);

        for (LeashAttachment original : new LeashAttachment[]{
                LeashAttachment.EMPTY,
                LeashAttachment.EMPTY.withConsent(consent).attachToHolder(holder, 8.0, 0xFFCC2255),
                LeashAttachment.EMPTY.withConsent(consent).anchorToTether(tetherPos, 6.0, 0xFF14161A)
        }) {
            DataResult<Tag> encoded = LeashAttachment.CODEC.encodeStart(NbtOps.INSTANCE, original);
            assertTrue(encoded.isSuccess(), "Failed to encode LeashAttachment to NBT: " + encoded.error());

            DataResult<LeashAttachment> decoded = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, encoded.getOrThrow());
            assertTrue(decoded.isSuccess(), "Failed to decode LeashAttachment from NBT: " + decoded.error());
            assertEquals(original, decoded.getOrThrow());
        }
    }

    @Test
    void leashAttachmentHandlesMissingAndCorruptNbtTagsGracefully() {
        // 1. Completely empty CompoundTag (missing all fields) -> safe default (allowAll=false, unleashed)
        CompoundTag emptyTag = new CompoundTag();
        DataResult<LeashAttachment> fromEmpty = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, emptyTag);
        assertTrue(fromEmpty.isSuccess(), "Missing NBT tags must decode cleanly to defaults");
        LeashAttachment defaulted = fromEmpty.getOrThrow();
        assertEquals(LeashAttachment.EMPTY, defaulted);
        assertFalse(defaulted.consent().allowAll());
        assertFalse(defaulted.isLeashed());

        // 2. Corrupt NBT with BOTH holder_uuid and tether_pos + oversized/negative/NaN max_length
        UUID holder = UUID.fromString("99999999-9999-4999-8999-999999999999");
        CompoundTag dualCorrupt = new CompoundTag();
        dualCorrupt.putString("holder_uuid", holder.toString());
        dualCorrupt.putIntArray("tether_pos", new int[]{10, 64, -20});
        dualCorrupt.putDouble("max_length", 999999.0);
        dualCorrupt.putInt("color_argb", 0xFF00AAFF);

        DataResult<LeashAttachment> fromDual = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, dualCorrupt);
        assertTrue(fromDual.isSuccess());
        LeashAttachment parsedDual = fromDual.getOrThrow();
        assertTrue(parsedDual.isHeldBy(holder), "Holder UUID takes precedence when corrupt NBT sets both");
        assertTrue(parsedDual.tetherPos().isEmpty(), "Tether pos must be cleared when holder UUID is present");
        assertEquals(LeashPhysics.MAX_CONFIGURABLE_LENGTH, parsedDual.maxLength(), 1.0e-6);

        // NaN / negative max_length -> safely clamped/defaulted
        CompoundTag nanLengthTag = new CompoundTag();
        nanLengthTag.putDouble("max_length", Double.NaN);
        LeashAttachment parsedNan = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, nanLengthTag).getOrThrow();
        assertEquals(LeashPhysics.DEFAULT_MAX_LENGTH, parsedNan.maxLength(), 1.0e-6);

        CompoundTag negLengthTag = new CompoundTag();
        negLengthTag.putDouble("max_length", -100.0);
        LeashAttachment parsedNeg = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, negLengthTag).getOrThrow();
        assertEquals(LeashPhysics.MIN_CONFIGURABLE_LENGTH, parsedNeg.maxLength(), 1.0e-6);

        // 3. Corrupt malformed UUID string -> fails gracefully via DataResult.isError() (no uncaught exception)
        CompoundTag badUuidTag = new CompoundTag();
        badUuidTag.putString("holder_uuid", "not-a-valid-uuid!!!");
        DataResult<LeashAttachment> badUuidResult = LeashAttachment.CODEC.parse(NbtOps.INSTANCE, badUuidTag);
        assertTrue(badUuidResult.isError(), "Malformed UUID must produce clean DataResult error");

        // 4. Corrupt trusted_uuids element type -> fails gracefully via DataResult.isError()
        CompoundTag badConsentTag = new CompoundTag();
        ListTag badList = new ListTag();
        badList.add(StringTag.valueOf("corrupt-uuid"));
        badConsentTag.put("trusted_uuids", badList);
        badConsentTag.putBoolean("allow_all", false);
        assertTrue(LeashConsentData.CODEC.parse(NbtOps.INSTANCE, badConsentTag).isError());
    }

    @Test
    void latexTapNbtSanitizationPreventsIntegerOverflowAndBufferCorruption() throws IOException {
        // Missing/zero defaults
        assertEquals(0, FluidMath.clampTapTickCounter(0, 100));
        assertEquals(0, FluidMath.clampVatAmount(0, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(0, FluidMath.computeTapFillStage(0, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(0, FluidMath.computeComparatorSignal(0, FluidMath.TAP_INTERNAL_BUFFER_MB));

        // Corrupt negative or Integer.MAX_VALUE tickCounter must NOT overflow or burst-produce
        assertEquals(0, FluidMath.clampTapTickCounter(Integer.MIN_VALUE, 100));
        assertEquals(0, FluidMath.clampTapTickCounter(-500, 100));
        assertEquals(100, FluidMath.clampTapTickCounter(Integer.MAX_VALUE, 100));
        assertEquals(100, FluidMath.clampTapTickCounter(1_000_000, 100));
        // Even if intervalTicks is corrupt (<= 0), minimum safe interval is 1
        assertEquals(1, FluidMath.clampTapTickCounter(50, 0));
        assertEquals(1, FluidMath.clampTapTickCounter(50, -10));

        // Corrupt buffer values clamped to [0, 250]
        assertEquals(0, FluidMath.clampVatAmount(Integer.MIN_VALUE, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(0, FluidMath.clampVatAmount(-1, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(250, FluidMath.clampVatAmount(999_999, FluidMath.TAP_INTERNAL_BUFFER_MB));
        assertEquals(250, FluidMath.clampVatAmount(Integer.MAX_VALUE, FluidMath.TAP_INTERNAL_BUFFER_MB));

        // Verify LatexTapBlockEntity actually invokes clamping on load and checks level.isLoaded(logPos)
        String code = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(TAP_BE_JAVA, StandardCharsets.UTF_8));
        assertTrue(code.contains("FluidMath.clampTapTickCounter("),
                "LatexTapBlockEntity must clamp tickCounter on load/tick");
        assertTrue(code.contains("FluidMath.clampVatAmount("),
                "LatexTapBlockEntity must clamp bufferMb on load");
        assertTrue(code.contains("if (!level.isLoaded(logPos))"),
                "LatexTapBlockEntity.serverTick must guard adjacent chunk log lookups with level.isLoaded");
    }

    @Test
    void latexVatNbtSanitizationHandlesMissingTagsOversizedAmountsAndCorruptFluids() throws IOException {
        // Overflow-safe vat clamping and fill arithmetic
        assertEquals(0, FluidMath.clampVatAmount(Integer.MIN_VALUE, 4000));
        assertEquals(0, FluidMath.clampVatAmount(-250, 4000));
        assertEquals(4000, FluidMath.clampVatAmount(4001, 4000));
        assertEquals(4000, FluidMath.clampVatAmount(Integer.MAX_VALUE, 4000));
        assertEquals(4000, FluidMath.computeVatFill(3500, Integer.MAX_VALUE, 4000));
        assertEquals(0, FluidMath.computeVatFill(500, Integer.MIN_VALUE, 4000));

        // Throttled sync thresholds
        assertTrue(FluidMath.shouldSyncVat(-1, 0, 4000, false, 0));
        assertTrue(FluidMath.shouldSyncVat(0, 50, 4000, false, 1));
        assertFalse(FluidMath.shouldSyncVat(50, 100, 4000, false, 5));
        assertTrue(FluidMath.shouldSyncVat(200, 250, 4000, false, 1));
        assertTrue(FluidMath.shouldSyncVat(950, 1000, 4000, false, 1));
        assertTrue(FluidMath.shouldSyncVat(50, 100, 4000, false, 20));

        // Verify LatexVatBlockEntity.loadAdditional clears missing Tank tag AND rejects non-latex fluids
        String code = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(VAT_BE_JAVA, StandardCharsets.UTF_8));
        assertTrue(code.contains("ifPresentOrElse("),
                "LatexVatBlockEntity.loadAdditional must reset tank when Tank tag is missing");
        assertTrue(code.contains("!FluidRegistry.isLatexFluid(stored)"),
                "LatexVatBlockEntity.loadAdditional must purge corrupt non-latex fluids");
        assertTrue(code.contains("FluidMath.clampVatAmount(amount, getCapacity())"),
                "LatexVatBlockEntity.loadAdditional must clamp loaded fluid amount to [0, capacity]");
    }

    @Test
    void vulcanizerNbtSanitizationClampsAllCountersFluidEnergyAndHandlesMissingTags() throws IOException {
        // 16-bit ContainerData overflow protection on all saved counters
        assertEquals(VulcanizerLogic.DEFAULT_COOK_TIME, VulcanizerLogic.clampCookTime(0));
        assertEquals(VulcanizerLogic.DEFAULT_COOK_TIME, VulcanizerLogic.clampCookTime(-100));
        assertEquals(VulcanizerLogic.DEFAULT_COOK_TIME, VulcanizerLogic.clampCookTime(Integer.MIN_VALUE));
        assertEquals(Short.MAX_VALUE, VulcanizerLogic.clampCookTime(Integer.MAX_VALUE));
        assertEquals(Short.MAX_VALUE, VulcanizerLogic.clampCookTime(50_000));

        assertEquals(0, VulcanizerLogic.clampProgress(-10, 200));
        assertEquals(200, VulcanizerLogic.clampProgress(999, 200));
        assertEquals(Short.MAX_VALUE, VulcanizerLogic.clampProgress(Integer.MAX_VALUE, Integer.MAX_VALUE));

        assertEquals(0, VulcanizerLogic.clampBurnTime(Integer.MIN_VALUE));
        assertEquals(0, VulcanizerLogic.clampBurnTime(-1));
        assertEquals(Short.MAX_VALUE, VulcanizerLogic.clampBurnTime(Integer.MAX_VALUE));

        assertEquals(150, VulcanizerLogic.clampBurnDuration(50, 150),
                "burnDuration must be raised to at least burnTime so progress ratio stays <= 100%");
        assertEquals(Short.MAX_VALUE, VulcanizerLogic.clampBurnDuration(Integer.MAX_VALUE, 100));

        assertEquals(0, VulcanizerLogic.clampFluid(-1, VulcanizerLogic.TANK_CAPACITY_MB));
        assertEquals(VulcanizerLogic.TANK_CAPACITY_MB,
                VulcanizerLogic.clampFluid(Integer.MAX_VALUE, VulcanizerLogic.TANK_CAPACITY_MB));

        assertEquals(0, VulcanizerLogic.clampEnergy(-1, VulcanizerLogic.ENERGY_CAPACITY_FE));
        assertEquals(VulcanizerLogic.ENERGY_CAPACITY_FE,
                VulcanizerLogic.clampEnergy(Integer.MAX_VALUE, VulcanizerLogic.ENERGY_CAPACITY_FE));

        // Verify VulcanizerBlockEntity.loadAdditional resets missing fluid_tank & energy and purges non-latex fluid
        String code = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(VULCANIZER_BE_JAVA, StandardCharsets.UTF_8));
        assertTrue(code.contains("VulcanizerLogic.clampCookTime("));
        assertTrue(code.contains("VulcanizerLogic.clampProgress("));
        assertTrue(code.contains("VulcanizerLogic.clampBurnTime("));
        assertTrue(code.contains("VulcanizerLogic.clampBurnDuration("));
        assertTrue(code.contains("!IndustrialForegoingCompat.isLatexFluid(stored)"),
                "VulcanizerBlockEntity.loadAdditional must reject corrupt non-latex fluid tags");
        assertTrue(code.contains("this.fluidTank.set(0, FluidResource.EMPTY, 0)"),
                "VulcanizerBlockEntity.loadAdditional must clear tank when tag is missing or corrupt");
        assertTrue(code.contains("this.energyStorage.set(0)"),
                "VulcanizerBlockEntity.loadAdditional must reset energy to 0 when tag is missing");

        // Verify TetherPostBlock remains stateless (no leaked entity refs in block state/BE) and notifies removal
        String tetherCode = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(TETHER_POST_JAVA, StandardCharsets.UTF_8));
        assertFalse(tetherCode.contains("implements EntityBlock"),
                "TetherPostBlock is stateless; tether state persists via LeashAttachment without leaking BE entity refs");
        assertTrue(tetherCode.contains("removedHandler"),
                "TetherPostBlock must expose removedHandler so breaking a post immediately detaches tethered entities");
        assertEquals(ModDataComponents.DEFAULT_LATEX_COLOR, LeashAttachment.DEFAULT_LEASH_COLOR);
        assertEquals(Optional.empty(), LeashAttachment.EMPTY.tetherPos());
    }
}
