using System;
using System.IO;
using System.Threading;

[assembly: System.Runtime.Versioning.SupportedOSPlatform("windows")]

namespace DesktopCat;

internal static class Program
{
    [STAThread]
    static void Main()
    {
        using var mutex = new Mutex(true, @"Local\DesktopCat.SingleInstance", out bool first);
        if (!first) return; // already running: the tray icon has the menu
        try
        {
            var settings = Settings.Load();
            var bank = new SpriteBank();
            new PetWindow(settings, bank).Run();
        }
        catch (Exception ex)
        {
            Log(ex);
        }
    }

    public static void Log(Exception ex)
    {
        try
        {
            string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "DesktopCat");
            Directory.CreateDirectory(dir);
            File.AppendAllText(Path.Combine(dir, "error.log"), $"[{DateTime.Now:u}] {ex}\n");
        }
        catch { }
    }
}
