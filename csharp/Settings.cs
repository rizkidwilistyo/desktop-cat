using System;
using System.Globalization;
using System.IO;
using Microsoft.Win32;

namespace DesktopCat;

internal sealed class Settings
{
    public double Size = 2.0;          // multiplier on top of Windows display scaling
    public bool ChaseCursor = true;    // cat sometimes notices and chases the cursor
    public bool ClimbWindows = true;   // cat may jump onto the top edge of the active window
    public bool HideInFullscreen = true;

    static string Dir => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "DesktopCat");
    static string FilePath => Path.Combine(Dir, "settings.txt");

    public static Settings Load()
    {
        var s = new Settings();
        try
        {
            if (!File.Exists(FilePath)) return s;
            foreach (var line in File.ReadAllLines(FilePath))
            {
                int eq = line.IndexOf('='); if (eq < 0) continue;
                string k = line[..eq].Trim(), v = line[(eq + 1)..].Trim();
                switch (k)
                {
                    case "size": double.TryParse(v, NumberStyles.Float, CultureInfo.InvariantCulture, out s.Size); break;
                    case "chase": s.ChaseCursor = v == "1"; break;
                    case "climb": s.ClimbWindows = v == "1"; break;
                    case "hideFullscreen": s.HideInFullscreen = v == "1"; break;
                }
            }
            if (s.Size < 0.5 || s.Size > 5) s.Size = 2.0;
            if (s.Size > 3) s.Size = 3.0;   // "Huge" was removed in v0.5
        }
        catch { }
        return s;
    }

    public void Save()
    {
        try
        {
            Directory.CreateDirectory(Dir);
            File.WriteAllText(FilePath,
                $"size={Size.ToString(CultureInfo.InvariantCulture)}\nchase={(ChaseCursor ? 1 : 0)}\nclimb={(ClimbWindows ? 1 : 0)}\nhideFullscreen={(HideInFullscreen ? 1 : 0)}\n");
        }
        catch { }
    }

    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

    public static bool StartWithWindows
    {
        get
        {
            try { using var k = Registry.CurrentUser.OpenSubKey(RunKey); return k?.GetValue("DesktopCat") != null; }
            catch { return false; }
        }
        set
        {
            try
            {
                using var k = Registry.CurrentUser.CreateSubKey(RunKey);
                if (value) k.SetValue("DesktopCat", "\"" + Environment.ProcessPath + "\"");
                else k.DeleteValue("DesktopCat", false);
            }
            catch { }
        }
    }
}
