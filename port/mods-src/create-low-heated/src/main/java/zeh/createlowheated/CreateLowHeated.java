package zeh.createlowheated;

import com.simibubi.create.api.boiler.BoilerHeater;
import com.simibubi.create.api.registry.CreateRegistries;
import com.simibubi.create.content.kinetics.mechanicalArm.ArmInteractionPointType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.CreativeModeTab;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.entity.BlockEntityType;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.event.lifecycle.FMLCommonSetupEvent;
import net.neoforged.neoforge.capabilities.Capabilities;
import net.neoforged.neoforge.capabilities.RegisterCapabilitiesEvent;
import net.neoforged.neoforge.event.BuildCreativeModeTabContentsEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import net.neoforged.neoforge.transfer.item.ItemResource;

/** Create Low-Heated for 26.4, cut down to its burner. See README.md for what is different from the original. */
@Mod(CreateLowHeated.MOD_ID)
public final class CreateLowHeated {
    public static final String MOD_ID = "createlowheated";

    static final TagKey<Item> STARTERS = TagKey.create(Registries.ITEM, id("burner_starters"));
    private static final TagKey<Item> FUEL_BLACKLIST =
            TagKey.create(Registries.ITEM, id("basic_burner_fuel_blacklist"));
    private static final ResourceKey<CreativeModeTab> CREATE_TAB =
            ResourceKey.create(Registries.CREATIVE_MODE_TAB, Identifier.fromNamespaceAndPath("create", "base"));

    private static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(MOD_ID);
    private static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(MOD_ID);
    private static final DeferredRegister<BlockEntityType<?>> BLOCK_ENTITIES =
            DeferredRegister.create(Registries.BLOCK_ENTITY_TYPE, MOD_ID);
    private static final DeferredRegister<ArmInteractionPointType> ARM_POINTS =
            DeferredRegister.create(CreateRegistries.ARM_INTERACTION_POINT_TYPE, MOD_ID);

    public static final DeferredBlock<BasicBurnerBlock> BASIC_BURNER = BLOCKS.registerBlock("basic_burner",
            BasicBurnerBlock::new, () -> BlockBehaviour.Properties.of()
                    .mapColor(MapColor.COLOR_GRAY)
                    .strength(1.5F, 6.0F)
                    .requiresCorrectToolForDrops()
                    .sound(BlockSoundSets.NETHERITE_BLOCK)
                    .noOcclusion()
                    .lightLevel(state -> state.getValue(BasicBurnerBlock.LIT) ? 15 : 0));
    static final DeferredItem<BlockItem> BASIC_BURNER_ITEM = ITEMS.registerSimpleBlockItem(BASIC_BURNER);
    static final DeferredHolder<BlockEntityType<?>, BlockEntityType<BasicBurnerBlockEntity>> BASIC_BURNER_ENTITY =
            BLOCK_ENTITIES.register("basic_burner",
                    () -> new BlockEntityType<>(BasicBurnerBlockEntity::new, BASIC_BURNER.get()));

    static {
        ARM_POINTS.register("basic_burner", BasicBurnerArmPoint::new);
    }

    public CreateLowHeated(IEventBus modBus) {
        BLOCKS.register(modBus);
        ITEMS.register(modBus);
        BLOCK_ENTITIES.register(modBus);
        ARM_POINTS.register(modBus);
        modBus.addListener(CreateLowHeated::onCommonSetup);
        modBus.addListener(CreateLowHeated::onRegisterCapabilities);
        modBus.addListener(CreateLowHeated::onCreativeTab);
    }

    private static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }

    private static void onCommonSetup(FMLCommonSetupEvent event) {
        event.enqueueWork(() -> BoilerHeater.REGISTRY.register(BASIC_BURNER.get(), BoilerHeater.BLAZE_BURNER));
    }

    private static void onRegisterCapabilities(RegisterCapabilitiesEvent event) {
        event.registerBlockEntity(Capabilities.Item.BLOCK, BASIC_BURNER_ENTITY.get(),
                (burner, side) -> burner.inventory());
    }

    private static void onCreativeTab(BuildCreativeModeTabContentsEvent event) {
        if (event.getTabKey() == CREATE_TAB) {
            event.accept(BASIC_BURNER_ITEM);
        }
    }

    static boolean isFuel(ItemStack stack) {
        return stack.has(DataComponents.COOKING_FUEL) && !stack.is(FUEL_BLACKLIST);
    }

    static boolean isFuel(ItemResource resource) {
        return !resource.isEmpty() && resource.getComponents().has(DataComponents.COOKING_FUEL)
                && !resource.typeHolder().is(FUEL_BLACKLIST);
    }
}
