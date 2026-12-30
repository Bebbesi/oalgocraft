using System.Text.RegularExpressions;
using NeoForgeServerManager.Services;

namespace NeoForgeServerManager;

/// <summary>
/// Sixteen Ages themed admin popup for managing a selected online player
/// (Kick, Ban, Pardon, Heal, Feed, Clear Effects, Kill, XP, Gamemode, OP/De-OP, TP Spawn, Clear Inv, Whisper/Custom).
/// </summary>
internal sealed class PlayerActionsDialog : Form
{
    private static readonly Regex SafePlayerNameRegex = new("^[A-Za-z0-9_]{1,32}$", RegexOptions.Compiled);

    private readonly PlayerTelemetry _player;
    private readonly int _spawnX;
    private readonly int _spawnY;
    private readonly int _spawnZ;
    private readonly Func<string, Task<string>> _sendCommandAsync;

    private readonly TextBox _reasonBox;
    private readonly TextBox _customBox;
    private readonly Label _feedbackLabel;

    public PlayerActionsDialog(
        PlayerTelemetry player,
        int spawnX,
        int spawnY,
        int spawnZ,
        Func<string, Task<string>> sendCommandAsync)
    {
        _player = player;
        _spawnX = spawnX;
        _spawnY = spawnY;
        _spawnZ = spawnZ;
        _sendCommandAsync = sendCommandAsync;

        Text = $"Player Actions — {player.Name}";
        Size = new Size(680, 748);
        MinimumSize = new Size(660, 720);
        StartPosition = FormStartPosition.CenterParent;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        BackColor = OalgoTheme.Bg;
        ForeColor = OalgoTheme.Ink;
        Font = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Regular, GraphicsUnit.Point);
        if (OalgoBackdrop.GetIcon() is { } icon) Icon = icon;

        var root = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 3,
            BackColor = OalgoTheme.Bg,
            Padding = new Padding(16)
        };
        root.RowStyles.Add(new RowStyle(SizeType.Absolute, 84));
        root.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        root.RowStyles.Add(new RowStyle(SizeType.Absolute, 48));
        Controls.Add(root);

        // Header card with player info + 5-bar ping icon
        var header = new OalgoCard
        {
            Dock = DockStyle.Fill,
            AccentBarColor = OalgoTheme.Good,
            Margin = new Padding(0, 0, 0, 10)
        };
        var (_, pingColor, pingText) = PingSignalRenderer.Classify(player.PingMs);
        header.Paint += (_, e) =>
        {
            PingSignalRenderer.Draw(e.Graphics, header.ClientSize.Width - 118, 22, 26, 20, player.PingMs);
            var pingFont = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Bold);
            TextRenderer.DrawText(
                e.Graphics,
                pingText,
                pingFont,
                new Rectangle(header.ClientSize.Width - 88, 18, 76, 28),
                pingColor,
                TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
        };
        var nameLbl = new Label
        {
            Text = player.IsOp ? $"{player.Name}  [OP]" : player.Name,
            AutoSize = true,
            BackColor = Color.Transparent,
            ForeColor = OalgoTheme.Ink,
            Font = OalgoFonts.Get("Segoe UI", 13.5f, FontStyle.Bold),
            Location = new Point(18, 12)
        };
        var subLbl = new Label
        {
            Text = $"{FormatDim(player.Dimension)}  ·  {player.Gamemode}  ·  HP {player.Health:0.#}/{player.MaxHealth:0.#}  ·  Food {player.Food}/20  ·  XP Lv {player.XpLevel}  ·  ({player.X}, {player.Y}, {player.Z})",
            AutoSize = false,
            Width = 500,
            Height = 22,
            AutoEllipsis = true,
            BackColor = Color.Transparent,
            ForeColor = OalgoTheme.Ink2,
            Font = OalgoFonts.Get("Segoe UI", 8.75f),
            Location = new Point(18, 42)
        };
        header.Controls.Add(nameLbl);
        header.Controls.Add(subLbl);
        root.Controls.Add(header, 0, 0);

        // Scrollable action sections
        var body = new BufferedFlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoScroll = true,
            BackColor = OalgoTheme.Bg,
            Margin = Padding.Empty
        };
        root.Controls.Add(body, 0, 1);

        // 1. Moderation
        var modSection = AddSection(body, "Moderation (Kick / Ban / Pardon)", 108);
        var reasonRow = new TableLayoutPanel { Width = 576, Height = 30, ColumnCount = 2, RowCount = 1, BackColor = OalgoTheme.Panel, Margin = new Padding(0, 0, 0, 6) };
        reasonRow.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 68));
        reasonRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        reasonRow.Controls.Add(new Label { Text = "Reason:", ForeColor = OalgoTheme.Muted, Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft, BackColor = Color.Transparent }, 0, 0);
        _reasonBox = new TextBox
        {
            Text = "Admin action",
            Dock = DockStyle.Fill,
            BackColor = OalgoTheme.Slot,
            ForeColor = OalgoTheme.Ink,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f)
        };
        reasonRow.Controls.Add(_reasonBox, 1, 0);
        modSection.Controls.Add(reasonRow);

        AddButtonRow(modSection,
            MakeBtn("Kick", OalgoTheme.Warning, () => RunTargetCmd(n => $"kick {n} {SanitizeText(_reasonBox.Text, "Kicked by admin")}")),
            MakeBtn("Ban", OalgoTheme.Danger, () => RunConfirmed($"Ban {player.Name} from the server?", n => $"ban {n} {SanitizeText(_reasonBox.Text, "Banned by admin")}")),
            MakeBtn("Pardon / Unban", OalgoTheme.Good, () => RunTargetCmd(n => $"pardon {n}")));

        // 2. Health & Status
        var healthSection = AddSection(body, "Health & Status", 76);
        AddButtonRow(healthSection,
            MakeBtn("Heal", OalgoTheme.Good, () => RunTargetCmd(n => $"effect give {n} minecraft:instant_health 1 10 true")),
            MakeBtn("Feed", OalgoTheme.Good, () => RunTargetCmd(n => $"effect give {n} minecraft:saturation 2 20 true")),
            MakeBtn("Clear Effects", OalgoTheme.Face, () => RunTargetCmd(n => $"effect clear {n}")),
            MakeBtn("Kill", OalgoTheme.Danger, () => RunConfirmed($"Kill {player.Name}?", n => $"kill {n}")));

        // 3. Experience (XP)
        var xpSection = AddSection(body, "Experience (XP)", 76);
        AddButtonRow(xpSection,
            MakeBtn("XP +1 Level", OalgoTheme.Accent, () => RunTargetCmd(n => $"experience add {n} 1 levels")),
            MakeBtn("XP +5 Levels", OalgoTheme.Accent, () => RunTargetCmd(n => $"experience add {n} 5 levels")),
            MakeBtn("XP +10 Levels", OalgoTheme.Accent, () => RunTargetCmd(n => $"experience add {n} 10 levels")),
            MakeBtn("Clear XP", OalgoTheme.Danger, () => RunTargetCmds(n => new[] { $"experience set {n} 0 levels", $"experience set {n} 0 points" })));

        // 4. Gamemode & Permissions
        var gmSection = AddSection(body, "Gamemode & Permissions", 116);
        AddButtonRow(gmSection,
            MakeBtn("Survival", OalgoTheme.Face, () => RunTargetCmd(n => $"gamemode survival {n}")),
            MakeBtn("Creative", OalgoTheme.Accent, () => RunTargetCmd(n => $"gamemode creative {n}")),
            MakeBtn("Spectator", OalgoTheme.Face, () => RunTargetCmd(n => $"gamemode spectator {n}")),
            MakeBtn("Adventure", OalgoTheme.Face, () => RunTargetCmd(n => $"gamemode adventure {n}")));
        AddButtonRow(gmSection,
            MakeBtn("OP", OalgoTheme.Good, () => RunTargetCmd(n => $"op {n}")),
            MakeBtn("De-OP", OalgoTheme.Warning, () => RunTargetCmd(n => $"deop {n}")),
            MakeBtn("TP to Spawn", OalgoTheme.Accent, () => RunTargetCmd(n => $"execute in minecraft:overworld run tp {n} {_spawnX} {_spawnY} {_spawnZ}")),
            MakeBtn("Clear Inventory", OalgoTheme.Danger, () => RunConfirmed($"Clear {player.Name}'s entire inventory?", n => $"clear {n}")));

        // 5. Whisper / Custom Command
        var customSection = AddSection(body, "Whisper / Custom Command", 108);
        _customBox = new TextBox
        {
            Width = 576,
            Height = 28,
            BackColor = OalgoTheme.Slot,
            ForeColor = OalgoTheme.Ink,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            PlaceholderText = "Message to whisper, or command (use {player} placeholder)...",
            Margin = new Padding(0, 0, 0, 6)
        };
        customSection.Controls.Add(_customBox);
        AddButtonRow(customSection,
            MakeBtn("Whisper", OalgoTheme.Accent, () =>
            {
                var msg = SanitizeText(_customBox.Text, "");
                if (string.IsNullOrEmpty(msg)) { SetFeedback("Enter a message to whisper.", OalgoTheme.Warning); return Task.CompletedTask; }
                return RunTargetCmd(n => $"msg {n} {msg}");
            }),
            MakeBtn("Run Custom Command", OalgoTheme.Face, () =>
            {
                var raw = SanitizeText(_customBox.Text, "");
                if (string.IsNullOrEmpty(raw)) { SetFeedback("Enter a command to execute.", OalgoTheme.Warning); return Task.CompletedTask; }
                try
                {
                    var safeName = SafeName();
                    var expanded = raw.Replace("{player}", safeName, StringComparison.OrdinalIgnoreCase).TrimStart('/');
                    return ExecuteSingleAsync(expanded);
                }
                catch (Exception ex)
                {
                    SetFeedback(ex.Message, OalgoTheme.Danger);
                    return Task.CompletedTask;
                }
            }));

        // Footer feedback + Close button
        var footer = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            RowCount = 1,
            BackColor = OalgoTheme.Bg,
            Margin = new Padding(0, 8, 0, 0)
        };
        footer.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        footer.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        _feedbackLabel = new Label
        {
            Text = "Ready — choose an action above.",
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            ForeColor = OalgoTheme.Ink2,
            BackColor = Color.Transparent,
            AutoEllipsis = true
        };
        var closeBtn = MakeBtn("Close", OalgoTheme.Face, () => { Close(); return Task.CompletedTask; });
        footer.Controls.Add(_feedbackLabel, 0, 0);
        footer.Controls.Add(closeBtn, 1, 0);
        root.Controls.Add(footer, 0, 2);
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        DarkModeHelper.EnableDarkTitleBar(Handle);
    }

    private FlowLayoutPanel AddSection(FlowLayoutPanel host, string title, int height)
    {
        var card = new OalgoCard
        {
            Width = 608,
            Height = height,
            Margin = new Padding(0, 0, 0, 8),
            FillColor = OalgoTheme.Panel
        };
        var lbl = new Label
        {
            Text = title,
            AutoSize = true,
            UseMnemonic = false,
            BackColor = Color.Transparent,
            ForeColor = OalgoTheme.Tag,
            Font = OalgoFonts.Get("Segoe UI", 9f, FontStyle.Bold),
            Location = new Point(14, 9)
        };
        card.Controls.Add(lbl);
        var inner = new BufferedFlowLayoutPanel
        {
            Location = new Point(14, 32),
            Size = new Size(580, height - 38),
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            BackColor = OalgoTheme.Panel
        };
        card.Controls.Add(inner);
        host.Controls.Add(card);
        return inner;
    }

    private static void AddButtonRow(FlowLayoutPanel section, params Button[] buttons)
    {
        var row = new BufferedFlowLayoutPanel
        {
            Width = 576,
            Height = 38,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = OalgoTheme.Panel,
            Margin = new Padding(0, 0, 0, 2)
        };
        foreach (var b in buttons)
        {
            b.Margin = new Padding(0, 0, 8, 0);
            row.Controls.Add(b);
        }
        section.Controls.Add(row);
    }

    private OalgoButton MakeBtn(string text, Color tone, Func<Task> onClick)
    {
        var isGood = tone == OalgoTheme.Good;
        var isDanger = tone == OalgoTheme.Danger;
        var isAccent = tone == OalgoTheme.Accent;
        var isWarn = tone == OalgoTheme.Warning;
        var btn = new OalgoButton
        {
            Text = text,
            AutoSize = true,
            MinimumSize = new Size(92, 34),
            Height = 34,
            FillColor = isGood ? Color.FromArgb(32, 62, 41)
                : isDanger ? Color.FromArgb(68, 30, 28)
                : isWarn ? Color.FromArgb(66, 52, 24)
                : isAccent ? Color.FromArgb(58, 41, 27)
                : OalgoTheme.Face,
            HoverFillColor = isGood ? Color.FromArgb(44, 86, 56)
                : isDanger ? Color.FromArgb(95, 42, 38)
                : OalgoTheme.FaceHi,
            BorderColor = isGood ? OalgoTheme.Good : isDanger ? OalgoTheme.Danger : isWarn ? OalgoTheme.Warning : isAccent ? OalgoTheme.EdgeHi : OalgoTheme.Edge,
            HoverBorderColor = OalgoTheme.EdgeHi,
            TextColor = OalgoTheme.Ink,
            Font = OalgoFonts.Get("Segoe UI", 9f, FontStyle.Bold),
            Padding = new Padding(12, 0, 12, 0)
        };
        btn.Click += async (_, _) =>
        {
            btn.Enabled = false;
            try { await onClick(); }
            finally { if (!btn.IsDisposed) btn.Enabled = true; }
        };
        return btn;
    }

    private string SafeName()
    {
        var trimmed = (_player.Name ?? "").Trim();
        if (!SafePlayerNameRegex.IsMatch(trimmed))
            throw new InvalidOperationException($"Invalid player name '{trimmed}'.");
        return trimmed;
    }

    private static string SanitizeText(string? raw, string fallback)
    {
        var cleaned = (raw ?? "").Replace('\r', ' ').Replace('\n', ' ').Trim();
        return string.IsNullOrEmpty(cleaned) ? fallback : cleaned;
    }

    private Task RunTargetCmd(Func<string, string> commandBuilder)
    {
        try
        {
            var cmd = commandBuilder(SafeName());
            return ExecuteSingleAsync(cmd);
        }
        catch (Exception ex)
        {
            SetFeedback(ex.Message, OalgoTheme.Danger);
            return Task.CompletedTask;
        }
    }

    private async Task RunTargetCmds(Func<string, string[]> commandBuilder)
    {
        try
        {
            var cmds = commandBuilder(SafeName());
            string lastReply = "";
            foreach (var cmd in cmds)
            {
                lastReply = await _sendCommandAsync(cmd);
            }
            SetFeedback(string.IsNullOrWhiteSpace(lastReply) ? $"Sent: {string.Join("; ", cmds)}" : lastReply, OalgoTheme.Good);
        }
        catch (Exception ex)
        {
            SetFeedback($"Error: {ex.Message}", OalgoTheme.Danger);
        }
    }

    private Task RunConfirmed(string prompt, Func<string, string> commandBuilder)
    {
        if (MessageBox.Show(this, prompt, "Confirm Admin Action", MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes)
            return Task.CompletedTask;
        return RunTargetCmd(commandBuilder);
    }

    private async Task ExecuteSingleAsync(string command)
    {
        try
        {
            var reply = await _sendCommandAsync(command);
            SetFeedback(string.IsNullOrWhiteSpace(reply) ? $"Executed: /{command}" : reply, OalgoTheme.Good);
        }
        catch (Exception ex)
        {
            SetFeedback($"Failed: {ex.Message}", OalgoTheme.Danger);
        }
    }

    private void SetFeedback(string text, Color color)
    {
        if (_feedbackLabel.IsDisposed) return;
        _feedbackLabel.Text = text;
        _feedbackLabel.ForeColor = color;
    }

    private static string FormatDim(string dim)
    {
        if (string.IsNullOrWhiteSpace(dim)) return "unknown";
        var colon = dim.IndexOf(':');
        return colon >= 0 && colon + 1 < dim.Length ? dim[(colon + 1)..] : dim;
    }
}
