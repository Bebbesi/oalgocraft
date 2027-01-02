package com.oalgocraft.createcontrol.client;

import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.createcontrol.model.MachineCategory;
import com.oalgocraft.createcontrol.model.MachineEntry;
import com.oalgocraft.createcontrol.model.MachineQuery;
import com.oalgocraft.createcontrol.model.MachineSort;
import com.oalgocraft.createcontrol.net.ActionPayload;
import com.oalgocraft.createcontrol.net.MachinePagePayload;
import com.oalgocraft.createcontrol.net.QueryPayload;
import com.simibubi.create.foundation.block.IBE;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.CycleButton;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.Tooltip;
import net.minecraft.client.gui.screens.ConfirmScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.locale.Language;
import net.minecraft.network.chat.CommonComponents;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.MutableComponent;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.EntityBlock;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;

/** The /control_create screen. It only shows the rows the server sent; searching, sorting and scrolling ask for new ones. */
final class ControlScreen extends Screen implements ControlClient.ActiveScreen {
    private static final int ROW = 20;
    private static final int PADDING = 8;
    private static final int SCROLLBAR = 6;
    private static final int DELETE = 16;
    private static final int NOTICE_TICKS = 100;
    private static final float TICK_MICROS = 50_000F;

    private static final int BACKGROUND = 0xF0161412;
    private static final int BRASS = 0xFFC79A4B;
    private static final int LINE = 0xFF3D352B;
    private static final int STRIPE = 0x18FFFFFF;
    private static final int HOVER = 0x30FFFFFF;
    private static final int SELECTED = 0x50C79A4B;
    private static final int TEXT = 0xFFF2EADC;
    private static final int MUTED = 0xFFA89D8C;
    private static final int GREEN = 0xFF7BC96F;
    private static final int YELLOW = 0xFFE8C04A;
    private static final int RED = 0xFFF0665A;

    private MachinePagePayload page;
    private String search = "";
    private Optional<MachineCategory> category = Optional.empty();
    private MachineSort sort = MachineSort.COST;
    private boolean descending = true;
    private int offset;
    private boolean dropItems = true;
    private final Map<Integer, MachineEntry> selected = new LinkedHashMap<>();
    private Component notice = CommonComponents.EMPTY;
    private int noticeTicks;
    private boolean confirming;
    private boolean draggingScrollbar;

    private int left;
    private int right;
    private int top;
    private int bottom;
    private int listTop;
    private int listBottom;
    private List<Column> columns = List.of();
    private final Map<Identifier, ItemStack> iconCache = new HashMap<>();
    private Language cachedLanguage;
    private List<LocalizedBlock> localizedBlocks = List.of();
    private Button deleteButton;
    private Button teleportButton;

    private record Column(MachineSort sort, Component title, int x, int width) {
    }

    private record LocalizedBlock(Identifier id, String lowerName) {
    }

    ControlScreen(MachinePagePayload page) {
        super(Component.translatable("create_control.title"));
        this.page = page;
    }

    @Override
    protected void init() {
        int panelWidth = Math.min(this.width - 12, 620);
        this.left = (this.width - panelWidth) / 2;
        this.right = this.left + panelWidth;
        this.top = 6;
        this.bottom = this.height - 6;
        int inner = this.left + PADDING;

        int filterWidth = 110;
        EditBox searchBox = new EditBox(this.font, inner, this.top + 34, panelWidth - 2 * PADDING - filterWidth - 4, 18,
                Component.translatable("create_control.search"));
        searchBox.setMaxLength(MachineQuery.MAX_SEARCH);
        searchBox.setHint(Component.translatable("create_control.search").withStyle(EditBox.SEARCH_HINT_STYLE));
        searchBox.setValue(this.search);
        searchBox.setResponder(value -> {
            if (!value.equals(this.search)) {
                this.search = value;
                this.offset = 0;
                this.sendQuery();
            }
        });
        this.addRenderableWidget(searchBox);

        List<Optional<MachineCategory>> categories = new ArrayList<>();
        categories.add(Optional.empty());
        for (MachineCategory value : MachineCategory.values()) {
            categories.add(Optional.of(value));
        }
        this.addRenderableWidget(CycleButton.<Optional<MachineCategory>>builder(
                        value -> value.map(MachineCategory::label).orElse(Component.translatable("create_control.category.all")), this.category)
                .withValues(categories)
                .displayOnlyValue()
                .create(this.right - PADDING - filterWidth, this.top + 33, filterWidth, 20, Component.translatable("create_control.category"),
                        (button, value) -> {
                            this.category = value;
                            this.offset = 0;
                            this.sendQuery();
                        }));

        this.listTop = this.top + 72;
        this.listBottom = this.listTop + Math.clamp((this.bottom - 32 - this.listTop) / ROW, 1, MachineQuery.MAX_LIMIT) * ROW;
        this.layoutColumns();

        int y = this.bottom - 26;
        this.deleteButton = null;
        this.teleportButton = null;
        if (this.page.admin()) {
            int width = adminButtonWidth(panelWidth);
            this.deleteButton = this.addRenderableWidget(Button.builder(Component.empty(), button -> this.confirmDelete(this.selected.values()))
                    .bounds(inner, y, width, 20).build());
            this.teleportButton = this.addRenderableWidget(Button.builder(Component.translatable("create_control.teleport"), button -> this.teleport())
                    .bounds(inner + width + 4, y, width, 20).build());
            this.addRenderableWidget(CycleButton.onOffBuilder(this.dropItems)
                    .withTooltip(value -> Tooltip.create(Component.translatable("create_control.drops.tooltip")))
                    .create(inner + 2 * (width + 4), y, width, 20, Component.translatable("create_control.drops"),
                            (button, value) -> this.dropItems = value));
        }
        this.addRenderableWidget(Button.builder(CommonComponents.GUI_DONE, button -> this.onClose())
                .bounds(this.right - PADDING - 70, y, 70, 20).build());
        this.updateButtons();
        this.sendQuery();
    }

    static int adminButtonWidth(int panelWidth) {
        return Math.min(120, Math.max(40, (panelWidth - 2 * PADDING - 70 - 16) / 3));
    }

    private void layoutColumns() {
        int start = this.left + PADDING + 20;
        int end = this.right - PADDING - SCROLLBAR - 2 - (this.page.admin() ? DELETE : 0);
        int width = end - start;
        boolean stress = width >= 330;
        List<Column> result = new ArrayList<>();
        int x = start;
        int owner = width * 18 / 100;
        int position = width * 20 / 100;
        int rotation = stress ? width * 15 / 100 : 0;
        int cost = width * 19 / 100;
        int name = width - owner - position - rotation - cost;
        result.add(new Column(MachineSort.NAME, Component.translatable("create_control.column.machine"), x, name));
        x += name;
        result.add(new Column(MachineSort.OWNER, Component.translatable("create_control.column.owner"), x, owner));
        x += owner;
        result.add(new Column(null, Component.translatable("create_control.column.position"), x, position));
        x += position;
        if (stress) {
            result.add(new Column(MachineSort.STRESS, Component.translatable("create_control.column.stress"), x, rotation));
            x += rotation;
        }
        result.add(new Column(MachineSort.COST, Component.translatable("create_control.column.cost"), x, cost));
        this.columns = result;
    }

    @Override
    public void update(MachinePagePayload next) {
        boolean adminChanged = next.admin() != this.page.admin();
        this.page = next;
        // Not next.offset(): that answers an older question when the player scrolls faster than the server replies.
        this.offset = Math.min(this.offset, this.maxOffset());
        next.rows().forEach(row -> this.selected.computeIfPresent(row.id(), (id, old) -> row));
        next.notice().ifPresent(text -> {
            this.notice = text;
            this.noticeTicks = NOTICE_TICKS;
        });
        if (adminChanged && !this.confirming) {
            this.selected.clear();
            this.rebuildWidgets();
        }
        this.updateButtons();
    }

    private void updateButtons() {
        if (this.deleteButton != null) {
            this.deleteButton.setMessage(Component.translatable("create_control.delete_selected", this.selected.size()));
            this.deleteButton.active = !this.selected.isEmpty();
            this.teleportButton.active = this.selected.size() == 1;
        }
    }

    private int visibleRows() {
        return (this.listBottom - this.listTop) / ROW;
    }

    private int maxOffset() {
        return Math.max(0, this.page.matchCount() - this.visibleRows());
    }

    private void sendQuery() {
        ClientPacketDistributor.sendToServer(new QueryPayload(new MachineQuery(this.search, this.localNameMatches(this.search), this.category, this.sort,
                this.descending, this.offset, this.visibleRows())));
    }

    /** The server only knows English names. Finds the blocks whose translated name matches, so "pressa" works in Italian. */
    private List<Identifier> localNameMatches(String search) {
        String wanted = search.strip().toLowerCase(Locale.ROOT);
        if (wanted.isEmpty()) {
            return List.of();
        }
        Language lang = Language.getInstance();
        if (lang != this.cachedLanguage) {
            List<LocalizedBlock> rebuilt = new ArrayList<>();
            for (Block block : BuiltInRegistries.BLOCK) {
                if (block instanceof IBE<?> || block instanceof EntityBlock) {
                    rebuilt.add(new LocalizedBlock(BuiltInRegistries.BLOCK.getKey(block),
                            block.getName().getString().toLowerCase(Locale.ROOT)));
                }
            }
            this.localizedBlocks = rebuilt;
            this.cachedLanguage = lang;
        }
        List<Identifier> matches = new ArrayList<>();
        for (int i = 0, n = this.localizedBlocks.size(); i < n; i++) {
            LocalizedBlock entry = this.localizedBlocks.get(i);
            if (entry.lowerName().contains(wanted)) {
                matches.add(entry.id());
                if (matches.size() >= MachineQuery.MAX_NAME_MATCHES) {
                    break;
                }
            }
        }
        return matches;
    }

    private void scrollTo(int target) {
        int clamped = Math.clamp(target, 0, this.maxOffset());
        if (clamped != this.offset) {
            this.offset = clamped;
            this.sendQuery();
        }
    }

    private void confirmDelete(Collection<MachineEntry> machines) {
        if (machines.isEmpty()) {
            return;
        }
        List<MachineEntry> targets = machines.stream().limit(ActionPayload.MAX_IDS).toList();
        MutableComponent message = targets.size() == 1
                ? Component.translatable("create_control.confirm.one", targets.getFirst().name(), ownerName(targets.getFirst()))
                : Component.translatable("create_control.confirm.many", targets.size());
        boolean blocks = targets.stream().anyMatch(machine -> !isMoving(machine));
        boolean moving = targets.stream().anyMatch(ControlScreen::isMoving);
        if (blocks) {
            message.append("\n").append(Component.translatable(this.dropItems ? "create_control.confirm.drops" : "create_control.confirm.no_drops")
                    .withStyle(this.dropItems ? ChatFormatting.GRAY : ChatFormatting.RED));
        }
        if (moving) {
            message.append("\n").append(Component.translatable("create_control.confirm.moving").withStyle(ChatFormatting.RED));
        }
        this.confirming = true;
        this.minecraft.gui.setScreen(new ConfirmScreen(confirmed -> {
            if (confirmed) {
                ClientPacketDistributor.sendToServer(new ActionPayload(ActionPayload.Action.DELETE,
                        targets.stream().map(MachineEntry::id).toList(), this.dropItems));
                targets.forEach(machine -> this.selected.remove(machine.id()));
            }
            this.confirming = false;
            this.minecraft.gui.setScreen(this);
        }, Component.translatable("create_control.confirm.title"), message, Component.translatable("create_control.confirm.yes"),
                CommonComponents.GUI_CANCEL));
    }

    private static boolean isMoving(MachineEntry machine) {
        return machine.category() == MachineCategory.CONTRAPTION || machine.category() == MachineCategory.TRAIN;
    }

    private void teleport() {
        if (this.selected.size() == 1) {
            ClientPacketDistributor.sendToServer(new ActionPayload(ActionPayload.Action.TELEPORT, List.copyOf(this.selected.keySet()), false));
        }
    }

    @Override
    public void tick() {
        super.tick();
        if (this.noticeTicks > 0) {
            this.noticeTicks--;
        }
    }

    @Override
    public void clearCaches() {
        this.confirming = false;
        this.selected.clear();
        this.iconCache.clear();
        this.localizedBlocks = List.of();
        this.cachedLanguage = null;
    }

    @Override
    public void removed() {
        super.removed();
        if (!this.confirming && ControlClient.current == this) {
            ControlClient.current = null;
            this.clearCaches();
            if (this.minecraft.getConnection() != null) {
                ClientPacketDistributor.sendToServer(new ActionPayload(ActionPayload.Action.CLOSE, List.of(), false));
            }
        }
    }

    @Override
    public boolean isPauseScreen() {
        return false;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        if (super.mouseClicked(event, doubleClick)) {
            return true;
        }
        if (!event.isLeftMouse()) {
            return false;
        }
        if (this.isOverScrollbar(event.x(), event.y())) {
            this.draggingScrollbar = true;
            this.dragScrollbar(event.y());
            return true;
        }
        if (event.y() >= this.listTop - 14 && event.y() < this.listTop) {
            for (Column column : this.columns) {
                if (column.sort != null && event.x() >= column.x && event.x() < column.x + column.width) {
                    this.descending = this.sort == column.sort ? !this.descending : column.sort == MachineSort.COST || column.sort == MachineSort.STRESS;
                    this.sort = column.sort;
                    this.offset = 0;
                    this.sendQuery();
                    return true;
                }
            }
        }
        MachineEntry row = this.rowAt(event.x(), event.y());
        if (row == null || !this.page.admin()) {
            return false;
        }
        if (this.isOverDelete(event.x())) {
            this.confirmDelete(List.of(row));
        } else if (this.selected.remove(row.id()) == null && this.selected.size() < ActionPayload.MAX_IDS) {
            this.selected.put(row.id(), row);
        }
        this.updateButtons();
        return true;
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        if (this.draggingScrollbar) {
            this.dragScrollbar(event.y());
            return true;
        }
        return super.mouseDragged(event, dx, dy);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        this.draggingScrollbar = false;
        return super.mouseReleased(event);
    }

    @Override
    public boolean mouseScrolled(double x, double y, double scrollX, double scrollY) {
        if (y >= this.listTop && y < this.listBottom && scrollY != 0) {
            this.scrollTo(this.offset - (int) Math.signum(scrollY) * 3);
            return true;
        }
        return super.mouseScrolled(x, y, scrollX, scrollY);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int step = switch (event.key()) {
            case InputConstants.KEY_PAGEUP -> -this.visibleRows();
            case InputConstants.KEY_PAGEDOWN -> this.visibleRows();
            default -> 0;
        };
        if (step != 0) {
            this.scrollTo(this.offset + step);
            return true;
        }
        return super.keyPressed(event);
    }

    private boolean isOverScrollbar(double x, double y) {
        return this.maxOffset() > 0 && x >= this.right - PADDING - SCROLLBAR && x < this.right - PADDING && y >= this.listTop && y < this.listBottom;
    }

    private void dragScrollbar(double y) {
        int thumb = this.thumbHeight();
        double share = (y - this.listTop - thumb / 2.0) / Math.max(1, this.listBottom - this.listTop - thumb);
        this.scrollTo((int) Math.round(share * this.maxOffset()));
    }

    private int thumbHeight() {
        int height = this.listBottom - this.listTop;
        return Math.clamp((long) height * this.visibleRows() / Math.max(1, this.page.matchCount()), 12, height);
    }

    private boolean isOverDelete(double x) {
        int end = this.right - PADDING - SCROLLBAR - 2;
        return this.page.admin() && x >= end - DELETE && x < end;
    }

    private MachineEntry rowAt(double x, double y) {
        if (x < this.left + PADDING || x >= this.right - PADDING - SCROLLBAR - 2 || y < this.listTop || y >= this.listBottom) {
            return null;
        }
        int index = (int) (y - this.listTop) / ROW;
        return index < this.page.rows().size() ? this.page.rows().get(index) : null;
    }

    @Override
    public void extractBackground(GuiGraphicsExtractor graphics) {
        super.extractBackground(graphics);
        graphics.fill(this.left, this.top, this.right, this.bottom, BACKGROUND);
        graphics.outline(this.left, this.top, this.right - this.left, this.bottom - this.top, BRASS);
    }

    @Override
    public void extractRenderState(GuiGraphicsExtractor graphics) {
        super.extractRenderState(graphics);
        this.drawHeader(graphics);
        float highest = 0;
        for (MachineEntry row : this.page.rows()) {
            highest = Math.max(highest, row.micros());
        }
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();
        MachineEntry hovered = this.rowAt(mouseX, mouseY);
        int shown = Math.min(this.visibleRows(), this.page.rows().size());
        for (int i = 0; i < shown; i++) {
            MachineEntry row = this.page.rows().get(i);
            this.drawRow(graphics, row, this.listTop + i * ROW, i, row == hovered, highest, mouseX);
        }
        if (shown == 0) {
            graphics.centeredText(this.font, Component.translatable(this.page.totalCount() == 0 ? "create_control.empty" : "create_control.no_match"),
                    (this.left + this.right) / 2, (this.listTop + this.listBottom) / 2 - 4, MUTED);
        }
        this.drawScrollbar(graphics);
        this.drawFooter(graphics);
        if (hovered != null) {
            if (this.isOverDelete(mouseX)) {
                graphics.setTooltipForNextFrame(Component.translatable("create_control.delete"), mouseX, mouseY);
            } else {
                graphics.setComponentTooltipForNextFrame(this.font, this.describe(hovered), mouseX, mouseY);
            }
        }
    }

    private void drawHeader(GuiGraphicsExtractor graphics) {
        int x = this.left + PADDING;
        graphics.text(this.font, this.title, x, this.top + 8, BRASS);
        Component server = Component.translatable("create_control.server", decimal(this.page.mspt()));
        graphics.text(this.font, server, this.right - PADDING - this.font.width(server), this.top + 8,
                this.page.mspt() < 40 ? GREEN : this.page.mspt() < 50 ? YELLOW : RED);
        Component total = this.page.measuring()
                ? Component.translatable("create_control.measuring", this.page.totalCount())
                : Component.translatable("create_control.total", this.page.totalCount(), time(this.page.totalMicros()), percent(this.page.totalMicros()));
        graphics.text(this.font, this.clip(total, this.right - this.left - 2 * PADDING), x, this.top + 21, TEXT);

        for (Column column : this.columns) {
            MutableComponent title = column.title.copy();
            if (column.sort == this.sort) {
                title.append(this.descending ? " ▼" : " ▲");
            }
            graphics.text(this.font, this.clip(title, column.width - 4), column.x, this.listTop - 12, column.sort == this.sort ? BRASS : MUTED);
        }
        graphics.horizontalLine(x, this.right - PADDING - 1, this.listTop - 2, LINE);
    }

    private void drawRow(GuiGraphicsExtractor graphics, MachineEntry row, int y, int index, boolean hovered, float highest, int mouseX) {
        int start = this.left + PADDING;
        int end = this.right - PADDING - SCROLLBAR - 2;
        if (this.selected.containsKey(row.id())) {
            graphics.fill(start, y, end, y + ROW, SELECTED);
        } else if (hovered) {
            graphics.fill(start, y, end, y + ROW, HOVER);
        } else if (((this.page.offset() + index) & 1) == 0) {
            graphics.fill(start, y, end, y + ROW, STRIPE);
        }
        graphics.fakeItem(this.icon(row), start + 1, y + 2);
        for (Column column : this.columns) {
            Component text;
            int color = TEXT;
            if (column.sort == MachineSort.NAME) {
                text = row.name();
            } else if (column.sort == MachineSort.OWNER) {
                text = ownerName(row);
                color = row.owner().isEmpty() ? MUTED : TEXT;
            } else if (column.sort == MachineSort.STRESS) {
                text = row.rpm() == 0 && row.stress() == 0 ? Component.literal("-") : Component.literal(stress(row.stress()) + " SU");
                color = row.stress() > 0 ? GREEN : row.stress() < 0 ? TEXT : MUTED;
            } else if (column.sort == MachineSort.COST) {
                text = this.page.measuring() ? Component.literal("...") : Component.literal(time(row.micros()));
                color = costColor(row.micros());
                if (shouldDrawCostBar(highest, row.micros())) {
                    graphics.fill(column.x, y + ROW - 4, column.x + Math.max(1, Math.round((column.width - 6) * row.micros() / highest)), y + ROW - 2, color);
                }
            } else {
                text = row.pos().map(pos -> Component.literal(pos.toShortString())).orElse(Component.translatable("create_control.hidden"));
                color = MUTED;
            }
            graphics.text(this.font, this.clip(text, column.width - 4), column.x, y + 5, color);
        }
        if (this.page.admin()) {
            graphics.centeredText(this.font, "✕", end - DELETE / 2, y + 6, hovered && this.isOverDelete(mouseX) ? RED : MUTED);
        }
    }

    private void drawScrollbar(GuiGraphicsExtractor graphics) {
        if (this.maxOffset() == 0) {
            return;
        }
        int x = this.right - PADDING - SCROLLBAR;
        int thumb = this.thumbHeight();
        int y = this.listTop + Math.round((float) (this.listBottom - this.listTop - thumb) * Math.min(this.offset, this.maxOffset()) / this.maxOffset());
        graphics.fill(x, this.listTop, x + SCROLLBAR, this.listBottom, STRIPE);
        graphics.fill(x, y, x + SCROLLBAR, y + thumb, this.draggingScrollbar ? BRASS : MUTED);
    }

    private void drawFooter(GuiGraphicsExtractor graphics) {
        int y = this.bottom - 20;
        int x = this.left + PADDING;
        Component text;
        if (this.noticeTicks > 0) {
            // Above the buttons, so the result of an action is not missed.
            graphics.fill(this.left + 1, this.listBottom - 14, this.right - 1, this.listBottom, 0xFF161412);
            graphics.centeredText(this.font, this.notice, (this.left + this.right) / 2, this.listBottom - 11, TEXT);
        }
        if (this.page.admin()) {
            return;
        }
        text = this.search.isBlank() && this.category.isEmpty()
                ? Component.translatable("create_control.read_only")
                : Component.translatable("create_control.matches", this.page.matchCount(), time(this.page.matchMicros()));
        graphics.text(this.font, this.clip(text, this.right - x - PADDING - 78), x, y, MUTED);
    }

    private List<Component> describe(MachineEntry row) {
        List<Component> lines = new ArrayList<>();
        lines.add(row.name().copy().withStyle(ChatFormatting.GOLD));
        lines.add(row.category().label().copy().withStyle(ChatFormatting.GRAY));
        lines.add(Component.translatable("create_control.tooltip.owner", ownerName(row)));
        lines.add(row.pos().isPresent()
                ? Component.translatable("create_control.tooltip.position", row.pos().get().toShortString(), row.dimension().toString())
                : Component.translatable("create_control.tooltip.position_hidden", row.dimension().toString()));
        if (row.rpm() != 0) {
            lines.add(Component.translatable("create_control.tooltip.speed", decimal(Math.abs(row.rpm()))));
        }
        if (row.stress() != 0) {
            lines.add(Component.translatable(row.stress() > 0 ? "create_control.tooltip.capacity" : "create_control.tooltip.stress",
                    stress(Math.abs(row.stress()))));
        }
        if (!this.page.measuring()) {
            lines.add(Component.translatable("create_control.tooltip.cost", time(row.micros()), percent(row.micros())));
        }
        lines.add(Component.literal(row.block().toString()).withStyle(ChatFormatting.DARK_GRAY));
        return lines;
    }

    private net.minecraft.util.FormattedCharSequence clip(Component text, int width) {
        if (this.font.width(text) <= width) {
            return text.getVisualOrderText();
        }
        String cut = this.font.plainSubstrByWidth(text.getString(), Math.max(0, width - this.font.width("...")));
        return Component.literal(cut + "...").withStyle(text.getStyle()).getVisualOrderText();
    }

    private ItemStack icon(MachineEntry row) {
        return this.iconCache.computeIfAbsent(row.block(), id -> {
            Block block = BuiltInRegistries.BLOCK.getValue(id);
            return new ItemStack(block.asItem() == Items.AIR ? Items.IRON_BLOCK : block.asItem());
        });
    }

    static boolean shouldDrawCostBar(float highest, float micros) {
        return highest > 0F && micros > 0F;
    }

    private static Component ownerName(MachineEntry row) {
        return row.owner().isEmpty() ? Component.translatable("create_control.unknown_owner") : Component.literal(row.owner());
    }

    private static int costColor(float micros) {
        return micros < 50 ? GREEN : micros < 250 ? YELLOW : RED;
    }

    private static String time(float micros) {
        return micros >= 1000 ? String.format(Locale.ROOT, "%.2f ms", micros / 1000) : String.format(Locale.ROOT, "%.1f µs", micros);
    }

    /** Share of the 50 ms a tick may take before the server lags. */
    private static String percent(float micros) {
        return String.format(Locale.ROOT, "%.2f%%", micros / TICK_MICROS * 100);
    }

    private static String decimal(float value) {
        return String.format(Locale.ROOT, "%.1f", value);
    }

    private static String stress(float value) {
        return String.format(Locale.ROOT, "%,.0f", value);
    }
}
