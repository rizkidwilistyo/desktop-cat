using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;

namespace DesktopCat;

internal sealed class Frame
{
    public int CellW, CellH, Baseline; // cell size; baseline = row where the paws touch the ground
    public int OffX, OffY, W, H;       // trimmed pixel block inside the cell
    public uint[] Px;                  // premultiplied BGRA (0xAARRGGBB little-endian), W*H
}

internal sealed class Anim
{
    public string Name;
    public Frame[] Frames;             // art faces right; the renderer mirrors for left
    public int Count => Frames.Length;
}

// Loads the sprite strips (embedded, or from a "Sprites" folder next to the exe so the
// art can be swapped without rebuilding). Only the compressed PNGs stay in memory; each
// scale change decodes them once, resizes, trims empty space and drops the full-size copy.
internal sealed class SpriteBank
{
    readonly Dictionary<string, (int frames, int w, int h, int baseline, byte[] png)> _raw = new();
    readonly Dictionary<string, Anim> _scaled = new();
    public double Scale { get; private set; } = -1;   // display scale, in reference-sheet pixels
    public double ArtScale { get; private set; } = 1; // stored art pixels per reference-sheet pixel
    public int MaxW, MaxAbove, MaxBelow;  // canvas metrics at current scale

    public SpriteBank()
    {
        string dir = Path.Combine(AppContext.BaseDirectory, "Sprites");
        bool external = File.Exists(Path.Combine(dir, "anims.txt"));
        string spec = external ? File.ReadAllText(Path.Combine(dir, "anims.txt")) : ReadResourceText("Sprites.anims.txt");
        foreach (var line0 in spec.Split('\n'))
        {
            var line = line0.Trim();
            if (line.Length == 0 || line.StartsWith("#")) continue;
            var p = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (p[0] == "artscale") { ArtScale = double.Parse(p[1], System.Globalization.CultureInfo.InvariantCulture); continue; }
            string name = p[0];
            int n = int.Parse(p[1]), w = int.Parse(p[2]), h = int.Parse(p[3]), b = int.Parse(p[4]);
            using Stream s = external ? File.OpenRead(Path.Combine(dir, name + ".png")) : OpenResource("Sprites." + name + ".png");
            using var ms = new MemoryStream();
            s.CopyTo(ms);
            _raw[name] = (n, w, h, b, ms.ToArray());
        }
    }

    public bool Has(string name) => _raw.ContainsKey(name);

    public void SetScale(double scale)
    {
        if (Math.Abs(scale - Scale) < 0.001) return;
        Scale = scale;
        _scaled.Clear();
        MaxW = MaxAbove = MaxBelow = 0;
        foreach (var (name, r) in _raw)
        {
            byte[] rgba = Png.Decode(new MemoryStream(r.png), out int sw, out int sh);
            var frames = new Frame[r.frames];
            for (int i = 0; i < r.frames; i++)
            {
                var src = new Frame { CellW = r.w, CellH = r.h, W = r.w, H = r.h, Baseline = r.baseline, Px = new uint[r.w * r.h] };
                for (int y = 0; y < r.h && y < sh; y++)
                    for (int x = 0; x < r.w; x++)
                    {
                        int sx = i * r.w + x; if (sx >= sw) continue;
                        int o = (y * sw + sx) * 4;
                        uint a = rgba[o + 3];
                        uint rr = (uint)(rgba[o] * a / 255), g = (uint)(rgba[o + 1] * a / 255), bl = (uint)(rgba[o + 2] * a / 255);
                        src.Px[y * r.w + x] = (a << 24) | (rr << 16) | (g << 8) | bl;
                    }
                frames[i] = Trim(Resize(src, scale / ArtScale));
            }
            _scaled[name] = new Anim { Name = name, Frames = frames };
            var f0 = frames[0];
            MaxW = Math.Max(MaxW, f0.CellW);
            MaxAbove = Math.Max(MaxAbove, f0.Baseline);
            MaxBelow = Math.Max(MaxBelow, f0.CellH - f0.Baseline);
        }
        GC.Collect();
    }

    public Anim Get(string name) => _scaled.TryGetValue(name, out var a) ? a : _scaled["idle"];

    static Frame Trim(Frame f)
    {
        int x0 = f.W, y0 = f.H, x1 = -1, y1 = -1;
        for (int y = 0; y < f.H; y++)
            for (int x = 0; x < f.W; x++)
                if ((f.Px[y * f.W + x] >> 24) != 0) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
        var t = new Frame { CellW = f.W, CellH = f.H, Baseline = f.Baseline };
        if (x1 < 0) { t.W = t.H = 0; t.Px = Array.Empty<uint>(); return t; }
        t.OffX = x0; t.OffY = y0; t.W = x1 - x0 + 1; t.H = y1 - y0 + 1;
        t.Px = new uint[t.W * t.H];
        for (int y = 0; y < t.H; y++) Array.Copy(f.Px, (y + y0) * f.W + x0, t.Px, y * t.W, t.W);
        return t;
    }

    // High-quality resample on premultiplied pixels: area averaging when shrinking
    // (keeps the upscaled art crisp), linear interpolation when enlarging.
    static Frame Resize(Frame src, double s)
    {
        int w = Math.Max(1, (int)Math.Round(src.W * s)), h = Math.Max(1, (int)Math.Round(src.H * s));
        var dst = new Frame { W = w, H = h, Baseline = (int)Math.Round(src.Baseline * s), Px = new uint[w * h] };
        if (w == src.W && h == src.H) { Array.Copy(src.Px, dst.Px, src.Px.Length); return dst; }
        // unpack to float planes
        var a = new float[4][];
        for (int c = 0; c < 4; c++) a[c] = new float[src.W * src.H];
        for (int i = 0; i < src.Px.Length; i++)
        {
            uint p = src.Px[i];
            a[0][i] = p >> 24; a[1][i] = (p >> 16) & 255; a[2][i] = (p >> 8) & 255; a[3][i] = p & 255;
        }
        var wx = Weights(src.W, w); var wy = Weights(src.H, h);
        var tmp = new float[4][]; var outp = new float[4][];
        for (int c = 0; c < 4; c++)
        {
            tmp[c] = new float[w * src.H];
            for (int y = 0; y < src.H; y++)
                for (int x = 0; x < w; x++)
                {
                    float acc = 0; foreach (var (i, k) in wx[x]) acc += a[c][y * src.W + i] * k;
                    tmp[c][y * w + x] = acc;
                }
            outp[c] = new float[w * h];
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                {
                    float acc = 0; foreach (var (i, k) in wy[y]) acc += tmp[c][i * w + x] * k;
                    outp[c][y * w + x] = acc;
                }
        }
        for (int i = 0; i < w * h; i++)
        {
            uint A = Clamp8(outp[0][i]);
            uint R = Math.Min(A, Clamp8(outp[1][i])), G = Math.Min(A, Clamp8(outp[2][i])), B = Math.Min(A, Clamp8(outp[3][i]));
            dst.Px[i] = (A << 24) | (R << 16) | (G << 8) | B;
        }
        return dst;
    }

    static uint Clamp8(float v) => (uint)Math.Clamp((int)(v + 0.5f), 0, 255);

    // contribution list for each destination index
    static (int, float)[][] Weights(int srcN, int dstN)
    {
        var res = new (int, float)[dstN][];
        double scale = (double)dstN / srcN;
        for (int d = 0; d < dstN; d++)
        {
            var list = new System.Collections.Generic.List<(int, float)>();
            if (scale < 1)
            {
                double s0 = d / scale, s1 = (d + 1) / scale;
                for (int i = (int)Math.Floor(s0); i < Math.Ceiling(s1) && i < srcN; i++)
                {
                    double cov = Math.Min(s1, i + 1) - Math.Max(s0, i);
                    if (cov > 0) list.Add((i, (float)(cov * scale)));
                }
            }
            else
            {
                double f = (d + 0.5) / scale - 0.5;
                int i0 = (int)Math.Floor(f); double t = f - i0;
                int a0 = Math.Clamp(i0, 0, srcN - 1), a1 = Math.Clamp(i0 + 1, 0, srcN - 1);
                list.Add((a0, (float)(1 - t))); list.Add((a1, (float)t));
            }
            res[d] = list.ToArray();
        }
        return res;
    }

    static Stream OpenResource(string name) =>
        Assembly.GetExecutingAssembly().GetManifestResourceStream(name) ?? throw new FileNotFoundException(name);

    static string ReadResourceText(string name)
    {
        using var r = new StreamReader(OpenResource(name));
        return r.ReadToEnd();
    }
}
