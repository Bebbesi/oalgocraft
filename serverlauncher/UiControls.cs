using System.Drawing.Drawing2D;
using System.Reflection;
using System.Runtime.InteropServices;

namespace NeoForgeServerManager;

internal static class OalgoTheme
{
    public static readonly Color Ink = Color.FromArgb(255, 241, 210);          // #FFF1D2
    public static readonly Color Ink2 = Color.FromArgb(217, 204, 180);         // #D9CCB4
    public static readonly Color Muted = Color.FromArgb(155, 146, 136);        // #9B9288
    public static readonly Color Tag = Color.FromArgb(233, 199, 122);          // #E9C77A
    public static readonly Color Edge = Color.FromArgb(197, 154, 71);          // #C59A47
    public static readonly Color EdgeSubtle = Color.FromArgb(118, 92, 49);     // #765C31
    public static readonly Color EdgeHi = Color.FromArgb(255, 217, 119);       // #FFD977
    public static readonly Color InsetLine = Color.FromArgb(173, 123, 57);     // #AD7B39
    public static readonly Color InsetLineHi = Color.FromArgb(255, 230, 163);  // #FFE6A3
    public static readonly Color Ring = Color.FromArgb(215, 0, 0, 0);          // #D7000000
    public static readonly Color Bg = Color.FromArgb(18, 13, 11);              // #120D0B
    public static readonly Color Sidebar = Color.FromArgb(22, 16, 13);         // #16100D
    public static readonly Color Panel = Color.FromArgb(33, 25, 19);           // #211913
    public static readonly Color Face = Color.FromArgb(43, 33, 28);            // #2B211C
    public static readonly Color FaceHi = Color.FromArgb(77, 48, 33);          // #4D3021
    public static readonly Color Tile = Color.FromArgb(24, 18, 14);            // #18120E
    public static readonly Color Slot = Color.FromArgb(11, 8, 6);              // #0B0806
    public static readonly Color Rule = Color.FromArgb(59, 45, 34);            // #3B2D22
    public static readonly Color PixelShadow = Color.FromArgb(42, 37, 30);     // #2A251E
    public static readonly Color Good = Color.FromArgb(155, 211, 127);         // #9BD37F
    public static readonly Color Warning = Color.FromArgb(233, 199, 122);      // #E9C77A
    public static readonly Color Danger = Color.FromArgb(240, 144, 124);       // #F0907C
    public static readonly Color Accent = Edge;
}

internal static class DarkModeHelper
{
    [DllImport("dwmapi.dll", PreserveSig = true)]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    private const int DwmwaUseImmersiveDarkMode = 20;
    private const int DwmwaUseImmersiveDarkModeBefore20H1 = 19;

    public static void EnableDarkTitleBar(IntPtr hwnd)
    {
        if (hwnd == IntPtr.Zero) return;
        try
        {
            var useDark = 1;
            if (DwmSetWindowAttribute(hwnd, DwmwaUseImmersiveDarkMode, ref useDark, sizeof(int)) != 0)
            {
                _ = DwmSetWindowAttribute(hwnd, DwmwaUseImmersiveDarkModeBefore20H1, ref useDark, sizeof(int));
            }
        }
        catch { }
    }
}

internal static class OalgoFonts
{
    private static readonly object Gate = new();
    private static readonly Dictionary<(string Family, float Size, FontStyle Style, GraphicsUnit Unit), Font> Cache = new();

    public static Font Get(string family, float size, FontStyle style = FontStyle.Regular, GraphicsUnit unit = GraphicsUnit.Point)
    {
        var key = (family, size, style, unit);
        lock (Gate)
        {
            if (Cache.TryGetValue(key, out var existing))
                return existing;
            var font = new Font(family, size, style, unit);
            Cache[key] = font;
            return font;
        }
    }

    public static void DisposeAll()
    {
        lock (Gate)
        {
            foreach (var font in Cache.Values)
            {
                try { font.Dispose(); } catch { }
            }
            Cache.Clear();
        }
    }
}

internal static class OalgoBackdrop
{
    private static readonly Lazy<Image?> Sky = new(() => LoadImage("OalgoCraft.Assets.sky.png"));
    private static readonly Lazy<Image?> Far = new(() => LoadImage("OalgoCraft.Assets.far.png"));
    private static readonly Lazy<Image?> Near = new(() => LoadImage("OalgoCraft.Assets.near.png"));
    private static readonly Lazy<Icon?> AppIcon = new(LoadIcon);

    private const int MaxCachedSizes = 8;
    private static readonly Dictionary<Size, Bitmap> CachedComposites = new();
    private static readonly LinkedList<Size> CacheLruOrder = new();
    private static readonly object CacheLock = new();

    public static Icon? GetIcon() => AppIcon.Value;

    public static void PaintBackdrop(Graphics g, Size size, int scrimAlpha = 148)
    {
        if (size.Width <= 0 || size.Height <= 0) return;
        lock (CacheLock)
        {
            var bmp = GetCompositeLocked(size);
            if (bmp is not null)
            {
                g.DrawImageUnscaled(bmp, 0, 0);
            }
            else
            {
                using var fallback = new SolidBrush(OalgoTheme.Bg);
                g.FillRectangle(fallback, 0, 0, size.Width, size.Height);
            }
        }

        if (scrimAlpha > 0)
        {
            using var scrim = new SolidBrush(Color.FromArgb(scrimAlpha, 14, 10, 8));
            g.FillRectangle(scrim, 0, 0, size.Width, size.Height);
        }
    }

    private static Bitmap? GetCompositeLocked(Size size)
    {
        if (Sky.Value is null && Far.Value is null && Near.Value is null) return null;
        if (CachedComposites.TryGetValue(size, out var existing))
        {
            CacheLruOrder.Remove(size);
            CacheLruOrder.AddFirst(size);
            return existing;
        }

        var bmp = new Bitmap(size.Width, size.Height);
        using (var g = Graphics.FromImage(bmp))
        {
            g.Clear(OalgoTheme.Bg);
            g.InterpolationMode = InterpolationMode.NearestNeighbor;
            g.PixelOffsetMode = PixelOffsetMode.Half;

            if (Sky.Value is { } sky)
            {
                DrawCover(g, sky, size);
            }
            if (Far.Value is { } far)
            {
                DrawBottomAligned(g, far, size);
            }
            if (Near.Value is { } near)
            {
                DrawBottomAligned(g, near, size);
            }
        }

        CachedComposites[size] = bmp;
        CacheLruOrder.AddFirst(size);
        while (CacheLruOrder.Count > MaxCachedSizes)
        {
            var evicted = CacheLruOrder.Last!.Value;
            CacheLruOrder.RemoveLast();
            if (CachedComposites.Remove(evicted, out var oldBmp))
                oldBmp.Dispose();
        }
        return bmp;
    }

    private static void DrawCover(Graphics g, Image img, Size target)
    {
        var scale = Math.Max((float)target.Width / img.Width, (float)target.Height / img.Height);
        var w = img.Width * scale;
        var h = img.Height * scale;
        var x = (target.Width - w) / 2f;
        var y = (target.Height - h) / 2f;
        g.DrawImage(img, x, y, w, h);
    }

    private static void DrawBottomAligned(Graphics g, Image img, Size target)
    {
        var scale = Math.Max((float)target.Width / img.Width, (float)target.Height / (img.Height * 1.45f));
        var w = img.Width * scale;
        var h = img.Height * scale;
        var x = (target.Width - w) / 2f;
        var y = target.Height - h;
        g.DrawImage(img, x, y, w, h);
    }

    private static Image? LoadImage(string resourceName)
    {
        try
        {
            using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(resourceName);
            if (stream is null) return null;
            using var img = Image.FromStream(stream);
            return new Bitmap(img);
        }
        catch { return null; }
    }

    private static Icon? LoadIcon()
    {
        try
        {
            using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("OalgoCraft.Assets.oalgocraft.ico");
            return stream is null ? null : new Icon(stream);
        }
        catch { return null; }
    }
}

internal class BufferedPanel : Panel
{
    public BufferedPanel()
    {
        DoubleBuffered = true;
        SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint | ControlStyles.ResizeRedraw, true);
    }
}

internal class BufferedFlowLayoutPanel : FlowLayoutPanel
{
    public BufferedFlowLayoutPanel()
    {
        DoubleBuffered = true;
        SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.AllPaintingInWmPaint | ControlStyles.ResizeRedraw, true);
    }
}

internal class OalgoCard : BufferedPanel
{
    public Color FillColor { get; set; } = Color.FromArgb(236, 33, 25, 19);
    public Color BorderColor { get; set; } = OalgoTheme.EdgeSubtle;
    public Color TopHighlightColor { get; set; } = OalgoTheme.InsetLine;
    public Color? AccentBarColor { get; set; }

    public OalgoCard()
    {
        BackColor = Color.FromArgb(33, 25, 19);
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
    }

    protected override void OnPaintBackground(PaintEventArgs e)
    {
        if (Width <= 4 || Height <= 4) return;
        var g = e.Graphics;
        g.Clear(OalgoTheme.Bg);

        using var ringPen = new Pen(OalgoTheme.Ring, 2f);
        g.DrawRectangle(ringPen, 1, 1, Width - 2, Height - 2);

        using var fillBrush = new SolidBrush(FillColor);
        g.FillRectangle(fillBrush, 2, 2, Width - 4, Height - 4);

        using var edgePen = new Pen(BorderColor, 2f);
        g.DrawRectangle(edgePen, 3, 3, Width - 6, Height - 6);

        using var lineBrush = new SolidBrush(TopHighlightColor);
        g.FillRectangle(lineBrush, 5, 5, Math.Max(0, Width - 10), 2);

        if (AccentBarColor is { } accent)
        {
            using var barBrush = new SolidBrush(accent);
            g.FillRectangle(barBrush, 4, 4, 4, Math.Max(0, Height - 8));
        }
    }
}

internal sealed class OalgoButton : Button
{
    private bool _hovered;
    private bool _pressed;

    public Color FillColor { get; set; } = OalgoTheme.Face;
    public Color HoverFillColor { get; set; } = OalgoTheme.FaceHi;
    public Color BorderColor { get; set; } = OalgoTheme.Edge;
    public Color HoverBorderColor { get; set; } = OalgoTheme.EdgeHi;
    public Color TextColor { get; set; } = OalgoTheme.Ink;
    public Color TopLineColor { get; set; } = OalgoTheme.InsetLine;
    public Color HoverTopLineColor { get; set; } = OalgoTheme.InsetLineHi;

    public OalgoButton()
    {
        DoubleBuffered = true;
        FlatStyle = FlatStyle.Flat;
        FlatAppearance.BorderSize = 0;
        BackColor = OalgoTheme.Panel;
        Cursor = Cursors.Hand;
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
    }

    protected override void OnMouseEnter(EventArgs e) { _hovered = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { _hovered = false; _pressed = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) { if (e.Button == MouseButtons.Left) { _pressed = true; Invalidate(); } base.OnMouseDown(e); }
    protected override void OnMouseUp(MouseEventArgs e) { _pressed = false; Invalidate(); base.OnMouseUp(e); }
    protected override void OnEnabledChanged(EventArgs e) { Invalidate(); base.OnEnabledChanged(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.Clear(Parent?.BackColor ?? OalgoTheme.Panel);
        if (Width <= 4 || Height <= 4) return;

        Color fill, border, line, text;
        if (!Enabled)
        {
            fill = Color.FromArgb(41, 37, 35);
            border = Color.FromArgb(102, 90, 73);
            line = Color.FromArgb(74, 64, 55);
            text = OalgoTheme.Muted;
        }
        else if (_pressed)
        {
            fill = HoverFillColor;
            border = HoverBorderColor;
            line = Color.FromArgb(122, 85, 40);
            text = TextColor;
        }
        else if (_hovered)
        {
            fill = HoverFillColor;
            border = HoverBorderColor;
            line = HoverTopLineColor;
            text = TextColor;
        }
        else
        {
            fill = FillColor;
            border = BorderColor;
            line = TopLineColor;
            text = TextColor;
        }

        using var ringPen = new Pen(OalgoTheme.Ring, 2f);
        g.DrawRectangle(ringPen, 1, 1, Width - 2, Height - 2);

        using var fillBrush = new SolidBrush(fill);
        g.FillRectangle(fillBrush, 2, 2, Width - 4, Height - 4);

        using var borderPen = new Pen(border, 2f);
        g.DrawRectangle(borderPen, 3, 3, Width - 6, Height - 6);

        using var lineBrush = new SolidBrush(line);
        g.FillRectangle(lineBrush, 5, 5, Math.Max(0, Width - 10), 2);

        var textRect = ClientRectangle;
        if (_pressed) textRect.Offset(0, 1);

        var shadowRect = textRect;
        shadowRect.Offset(1, 2);
        const TextFormatFlags flags = TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix;
        TextRenderer.DrawText(g, Text, Font, shadowRect, OalgoTheme.PixelShadow, flags);
        TextRenderer.DrawText(g, Text, Font, textRect, text, flags);
    }
}

internal sealed class NavButton : Button
{
    private bool _hovered;
    private bool _isActive;

    public bool IsActive
    {
        get => _isActive;
        set
        {
            if (_isActive == value) return;
            _isActive = value;
            Invalidate();
        }
    }

    public string Glyph { get; set; } = "";
    public Color SidebarColor { get; set; } = OalgoTheme.Sidebar;

    public NavButton()
    {
        DoubleBuffered = true;
        FlatStyle = FlatStyle.Flat;
        FlatAppearance.BorderSize = 0;
        Cursor = Cursors.Hand;
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
    }

    protected override void OnMouseEnter(EventArgs e) { _hovered = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { _hovered = false; Invalidate(); base.OnMouseLeave(e); }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.Clear(SidebarColor);

        if (_isActive || _hovered)
        {
            var bg = _isActive ? OalgoTheme.FaceHi : OalgoTheme.Face;
            var border = _isActive ? OalgoTheme.Edge : OalgoTheme.EdgeSubtle;

            using var ringPen = new Pen(OalgoTheme.Ring, 1.5f);
            g.DrawRectangle(ringPen, 1, 1, Width - 2, Height - 2);

            using var bgBrush = new SolidBrush(bg);
            g.FillRectangle(bgBrush, 2, 2, Width - 4, Height - 4);

            using var borderPen = new Pen(border, 1.5f);
            g.DrawRectangle(borderPen, 2, 2, Width - 4, Height - 4);

            if (_isActive)
            {
                using var barBrush = new SolidBrush(OalgoTheme.EdgeHi);
                g.FillRectangle(barBrush, 3, 6, 4, Height - 12);
            }
        }

        var textColor = _isActive ? OalgoTheme.Ink : (_hovered ? OalgoTheme.Ink2 : OalgoTheme.Muted);
        const TextFormatFlags centerFlags = TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix;
        const TextFormatFlags leftFlags = TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix;

        if (!string.IsNullOrEmpty(Glyph))
        {
            var glyphRect = new Rectangle(14, 0, 24, Height);
            TextRenderer.DrawText(g, Glyph, Font, glyphRect, _isActive ? OalgoTheme.EdgeHi : textColor, centerFlags);
        }

        var labelRect = new Rectangle(42, 0, Width - 50, Height);
        var shadowRect = labelRect;
        shadowRect.Offset(1, 1);
        TextRenderer.DrawText(g, Text, Font, shadowRect, OalgoTheme.PixelShadow, leftFlags);
        TextRenderer.DrawText(g, Text, Font, labelRect, textColor, leftFlags);
    }
}

internal sealed class StatusPill : Control
{
    private string _statusText = "SERVER OFFLINE";
    private Color _dotColor = OalgoTheme.Muted;

    public StatusPill()
    {
        DoubleBuffered = true;
        Height = 32;
        Font = OalgoFonts.Get("Segoe UI", 8.5f, FontStyle.Bold, GraphicsUnit.Point);
        SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
    }

    public void SetStatus(string text, Color dotColor)
    {
        if (_statusText == text && _dotColor == dotColor) return;
        _statusText = text;
        _dotColor = dotColor;
        var textSize = TextRenderer.MeasureText(_statusText, Font, Size.Empty, TextFormatFlags.NoPrefix);
        Width = Math.Max(154, textSize.Width + 40);
        Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.Clear(Parent?.BackColor ?? OalgoTheme.Bg);
        if (Width <= 4 || Height <= 4) return;

        using var ringPen = new Pen(OalgoTheme.Ring, 2f);
        g.DrawRectangle(ringPen, 1, 1, Width - 2, Height - 2);

        using var bgBrush = new SolidBrush(OalgoTheme.Face);
        g.FillRectangle(bgBrush, 2, 2, Width - 4, Height - 4);

        using var borderPen = new Pen(_dotColor == OalgoTheme.Muted ? OalgoTheme.EdgeSubtle : _dotColor, 1.5f);
        g.DrawRectangle(borderPen, 2, 2, Width - 4, Height - 4);

        g.SmoothingMode = SmoothingMode.AntiAlias;
        using var glowBrush = new SolidBrush(Color.FromArgb(65, _dotColor.R, _dotColor.G, _dotColor.B));
        g.FillEllipse(glowBrush, 10, (Height - 12) / 2, 12, 12);
        using var dotBrush = new SolidBrush(_dotColor);
        g.FillEllipse(dotBrush, 12, (Height - 8) / 2, 8, 8);

        var textRect = new Rectangle(28, 0, Width - 34, Height);
        TextRenderer.DrawText(g, _statusText, Font, textRect, _dotColor, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
    }
}

internal sealed class MetricTile : BufferedPanel
{
    public Label ValueLabel { get; }
    private double? _progressPercent;
    private Color _progressColor = OalgoTheme.Edge;

    public MetricTile(string title, string initialValue)
    {
        BackColor = OalgoTheme.Tile;
        Padding = new Padding(12, 8, 12, 10);

        var titleLabel = new Label
        {
            Text = title,
            AutoSize = true,
            BackColor = Color.Transparent,
            ForeColor = OalgoTheme.Tag,
            Font = OalgoFonts.Get("Segoe UI", 7.5f, FontStyle.Bold, GraphicsUnit.Point),
            Location = new Point(12, 8)
        };
        Controls.Add(titleLabel);

        ValueLabel = new Label
        {
            Text = initialValue,
            AutoSize = false,
            AutoEllipsis = true,
            BackColor = Color.Transparent,
            ForeColor = OalgoTheme.Ink,
            Font = OalgoFonts.Get("Segoe UI", 11.5f, FontStyle.Bold, GraphicsUnit.Point),
            Location = new Point(12, 27),
            Height = 24,
            Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Top
        };
        Controls.Add(ValueLabel);
        Resize += (_, _) => ValueLabel.Width = Math.Max(40, ClientSize.Width - 24);
    }

    public void SetProgress(double? percent, Color barColor)
    {
        double? clamped = percent is { } p ? Math.Clamp(p, 0d, 100d) : null;
        if (_progressPercent == clamped && _progressColor == barColor) return;
        _progressPercent = clamped;
        _progressColor = barColor;
        Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        if (Width <= 4 || Height <= 4) return;

        using var borderPen = new Pen(OalgoTheme.Rule, 1.5f);
        e.Graphics.DrawRectangle(borderPen, 1, 1, Width - 2, Height - 2);

        using var topPen = new Pen(Color.FromArgb(80, OalgoTheme.Edge.R, OalgoTheme.Edge.G, OalgoTheme.Edge.B), 1f);
        e.Graphics.DrawLine(topPen, 2, 2, Width - 3, 2);

        if (_progressPercent is not { } pct || Width < 40 || Height < 50) return;

        var trackRect = new RectangleF(12, Height - 9, Width - 24, 4f);
        using var trackBrush = new SolidBrush(OalgoTheme.Slot);
        e.Graphics.FillRectangle(trackBrush, trackRect);

        var fillWidth = (float)(trackRect.Width * (pct / 100.0));
        if (fillWidth > 1f)
        {
            using var fillBrush = new SolidBrush(_progressColor);
            e.Graphics.FillRectangle(fillBrush, trackRect.X, trackRect.Y, Math.Max(3f, fillWidth), trackRect.Height);
        }
    }
}

/// <summary>Draws Minecraft-style 5-bar signal strength icon color-coded by latency in milliseconds.</summary>
internal static class PingSignalRenderer
{
    public static readonly Color Orange = Color.FromArgb(232, 155, 76);

    public static (int LitBars, Color BarColor, string Text) Classify(int pingMs)
    {
        if (pingMs < 0) return (0, OalgoTheme.Muted, "— ms");
        if (pingMs < 50) return (5, OalgoTheme.Good, $"{pingMs} ms");
        if (pingMs < 100) return (4, OalgoTheme.Good, $"{pingMs} ms");
        if (pingMs < 150) return (3, OalgoTheme.Warning, $"{pingMs} ms");
        if (pingMs < 300) return (2, Orange, $"{pingMs} ms");
        return (1, OalgoTheme.Danger, $"{pingMs} ms");
    }

    public static void Draw(Graphics g, int x, int y, int width, int height, int pingMs)
    {
        var (litBars, color, _) = Classify(pingMs);
        const int totalBars = 5;
        var gap = 2;
        var barWidth = Math.Max(3, (width - gap * (totalBars - 1)) / totalBars);
        var darkSlot = Color.FromArgb(62, 52, 44);
        var shadow = OalgoTheme.PixelShadow;

        using var litBrush = new SolidBrush(color);
        using var offBrush = new SolidBrush(darkSlot);
        using var shadowBrush = new SolidBrush(shadow);

        for (var i = 0; i < totalBars; i++)
        {
            var barHeight = Math.Max(4, (int)Math.Round(height * ((i + 1) / (double)totalBars)));
            var bx = x + i * (barWidth + gap);
            var by = y + (height - barHeight);
            g.FillRectangle(shadowBrush, bx + 1, by + 1, barWidth, barHeight);
            g.FillRectangle(i < litBars ? litBrush : offBrush, bx, by, barWidth, barHeight);
        }
    }
}
