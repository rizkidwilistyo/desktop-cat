using System;
using System.IO;
using System.IO.Compression;

namespace DesktopCat;

// Minimal PNG reader: 8-bit RGBA / RGB, non-interlaced (what the sprite strips use).
// Returns straight (non-premultiplied) RGBA bytes.
internal static class Png
{
    public static byte[] Decode(Stream s, out int width, out int height)
    {
        using var br = new BinaryReader(s);
        byte[] sig = br.ReadBytes(8);
        if (sig.Length != 8 || sig[0] != 0x89 || sig[1] != (byte)'P') throw new InvalidDataException("Not a PNG");
        width = height = 0;
        int colorType = 0, bitDepth = 0, interlace = 0;
        var idat = new MemoryStream();
        while (true)
        {
            int len = ReadBE(br);
            string type = new string(new[] { (char)br.ReadByte(), (char)br.ReadByte(), (char)br.ReadByte(), (char)br.ReadByte() });
            byte[] data = br.ReadBytes(len);
            br.ReadInt32(); // crc
            if (type == "IHDR")
            {
                width = BE(data, 0); height = BE(data, 4);
                bitDepth = data[8]; colorType = data[9]; interlace = data[12];
            }
            else if (type == "IDAT") idat.Write(data, 0, data.Length);
            else if (type == "IEND") break;
        }
        if (bitDepth != 8 || interlace != 0 || (colorType != 6 && colorType != 2))
            throw new InvalidDataException("Sprite PNGs must be 8-bit RGBA or RGB, non-interlaced");
        int bpp = colorType == 6 ? 4 : 3;
        int stride = width * bpp;
        idat.Position = 0;
        using var z = new ZLibStream(idat, CompressionMode.Decompress);
        var raw = new byte[(stride + 1) * height];
        int read = 0;
        while (read < raw.Length) { int n = z.Read(raw, read, raw.Length - read); if (n <= 0) break; read += n; }

        var outp = new byte[width * height * 4];
        var prev = new byte[stride];
        var cur = new byte[stride];
        for (int y = 0; y < height; y++)
        {
            int f = raw[y * (stride + 1)];
            Buffer.BlockCopy(raw, y * (stride + 1) + 1, cur, 0, stride);
            for (int i = 0; i < stride; i++)
            {
                int a = i >= bpp ? cur[i - bpp] : 0, b = prev[i], c = i >= bpp ? prev[i - bpp] : 0;
                int v = cur[i];
                switch (f)
                {
                    case 1: v += a; break;
                    case 2: v += b; break;
                    case 3: v += (a + b) >> 1; break;
                    case 4:
                        int p = a + b - c, pa = Math.Abs(p - a), pb = Math.Abs(p - b), pc = Math.Abs(p - c);
                        v += (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c); break;
                }
                cur[i] = (byte)v;
            }
            for (int x = 0; x < width; x++)
            {
                int o = (y * width + x) * 4, si = x * bpp;
                outp[o] = cur[si]; outp[o + 1] = cur[si + 1]; outp[o + 2] = cur[si + 2];
                outp[o + 3] = bpp == 4 ? cur[si + 3] : (byte)255;
            }
            (prev, cur) = (cur, prev);
        }
        return outp;
    }

    static int ReadBE(BinaryReader br) { var b = br.ReadBytes(4); return BE(b, 0); }
    static int BE(byte[] b, int o) => (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3];
}
