// v2.103 (Boss, 29 Dec 2026): CRM 360 Windows app — settings, log, embedded DLLs, saved PC link, quit flag, JSON.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace Crm360
{
    internal static class Config
    {
        public const string DefaultServer = "https://yescore.dpdns.org";
        public const string AppName = "CRM 360";
        public const string RunValue = "CRM360";
        public const string TaskName = "CRM360 App";

        public static string InstallDir
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CRM360App"); }
        }

        public static string ExePath { get { return Path.Combine(InstallDir, "CRM360.exe"); } }
        public static string DataDir { get { return Path.Combine(InstallDir, "data"); } }
        public static string WebDataDir { get { return Path.Combine(InstallDir, "WebView2"); } }

        /// <summary>The CRM address. A file data\server.txt can change it (e.g. for testing).</summary>
        public static string Server
        {
            get
            {
                try
                {
                    var f = Path.Combine(DataDir, "server.txt");
                    if (File.Exists(f))
                    {
                        var s = File.ReadAllText(f).Trim().TrimEnd('/');
                        if (s.StartsWith("https://") || s.StartsWith("http://")) return s;
                    }
                }
                catch { }
                return DefaultServer;
            }
        }

        public static Version AppVersion { get { return Assembly.GetExecutingAssembly().GetName().Version; } }

        public static string VersionText
        {
            get { var v = AppVersion; return v.Major + "." + v.Minor + "." + v.Build; }
        }
    }

    internal static class Log
    {
        private static readonly object Gate = new object();

        public static void Write(string msg)
        {
            try
            {
                lock (Gate)
                {
                    Directory.CreateDirectory(Config.DataDir);
                    var f = Path.Combine(Config.DataDir, "log.txt");
                    if (File.Exists(f) && new FileInfo(f).Length > 512 * 1024)
                    {
                        var old = f + ".old";
                        if (File.Exists(old)) File.Delete(old);
                        File.Move(f, old);
                    }
                    File.AppendAllText(f, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + msg + Environment.NewLine);
                }
            }
            catch { }
        }
    }

    /// <summary>The WebView2 DLLs are inside the .exe; they are written next to it on start.</summary>
    internal static class Embedded
    {
        public static void Extract(string dir)
        {
            Directory.CreateDirectory(dir);
            string arch = Environment.Is64BitProcess ? "x64" : "x86";
            if (IsArm64()) arch = "arm64";
            Write("wv2.core.dll", Path.Combine(dir, "Microsoft.Web.WebView2.Core.dll"));
            Write("wv2.winforms.dll", Path.Combine(dir, "Microsoft.Web.WebView2.WinForms.dll"));
            if (!Write("wv2.loader." + arch + ".dll", Path.Combine(dir, "WebView2Loader.dll")))
                Write("wv2.loader.x64.dll", Path.Combine(dir, "WebView2Loader.dll"));
        }

        private static bool IsArm64()
        {
            try
            {
                var a = Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE") ?? "";
                var w = Environment.GetEnvironmentVariable("PROCESSOR_ARCHITEW6432") ?? "";
                return a.Equals("ARM64", StringComparison.OrdinalIgnoreCase) || w.Equals("ARM64", StringComparison.OrdinalIgnoreCase);
            }
            catch { return false; }
        }

        private static bool Write(string resource, string path)
        {
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(resource))
            {
                if (s == null) return false;
                var bytes = new byte[s.Length];
                int read = 0;
                while (read < bytes.Length)
                {
                    int n = s.Read(bytes, read, bytes.Length - read);
                    if (n <= 0) break;
                    read += n;
                }
                try
                {
                    if (File.Exists(path) && new FileInfo(path).Length == bytes.Length) return true;
                    File.WriteAllBytes(path, bytes);
                }
                catch (IOException) { /* in use by another copy: it is the same file */ }
                return true;
            }
        }

        public static Assembly Resolve(object sender, ResolveEventArgs e)
        {
            try
            {
                var name = new AssemblyName(e.Name).Name;
                if (!name.StartsWith("Microsoft.Web.WebView2", StringComparison.OrdinalIgnoreCase)) return null;
                var dir = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
                var f = Path.Combine(dir, name + ".dll");
                if (!File.Exists(f)) f = Path.Combine(Config.InstallDir, name + ".dll");
                return File.Exists(f) ? Assembly.LoadFrom(f) : null;
            }
            catch { return null; }
        }
    }

    /// <summary>This PC's link to the person's CRM account (a desktop code), kept encrypted for this Windows user.</summary>
    internal static class TokenStore
    {
        private static string FilePath { get { return Path.Combine(Config.DataDir, "link.bin"); } }

        public static string Load()
        {
            try
            {
                if (!File.Exists(FilePath)) return null;
                var raw = ProtectedData.Unprotect(File.ReadAllBytes(FilePath), null, DataProtectionScope.CurrentUser);
                var s = Encoding.UTF8.GetString(raw);
                return s.StartsWith("ct360d_") ? s : null;
            }
            catch { return null; }
        }

        public static void Save(string token)
        {
            Directory.CreateDirectory(Config.DataDir);
            var enc = ProtectedData.Protect(Encoding.UTF8.GetBytes(token), null, DataProtectionScope.CurrentUser);
            File.WriteAllBytes(FilePath, enc);
        }

        public static void Clear()
        {
            try { if (File.Exists(FilePath)) File.Delete(FilePath); } catch { }
        }
    }

    /// <summary>When the Boss / management quit the app, the watchdog leaves it closed until the next Windows login
    /// (or for a few minutes during an update).</summary>
    internal static class QuitFlag
    {
        private static string FilePath { get { return Path.Combine(Config.DataDir, "quit.flag"); } }

        public static void Set(TimeSpan forHowLong)
        {
            try
            {
                Directory.CreateDirectory(Config.DataDir);
                File.WriteAllText(FilePath, DateTime.UtcNow.Add(forHowLong).Ticks.ToString());
            }
            catch { }
        }

        public static bool Active()
        {
            try
            {
                if (!File.Exists(FilePath)) return false;
                long t;
                return long.TryParse(File.ReadAllText(FilePath).Trim(), out t) && DateTime.UtcNow.Ticks < t;
            }
            catch { return false; }
        }

        public static void Clear()
        {
            try { if (File.Exists(FilePath)) File.Delete(FilePath); } catch { }
        }
    }

    /// <summary>v1.0.1: a one-time login pass handed over by the browser (crm360://login?t=…).</summary>
    internal static class Handoff
    {
        private static string FilePath { get { return Path.Combine(Config.DataDir, "handoff.txt"); } }

        public static void Save(string link)
        {
            try
            {
                var i = link.IndexOf("t=", StringComparison.OrdinalIgnoreCase);
                if (i < 0) return;
                var t = link.Substring(i + 2);
                var amp = t.IndexOf('&');
                if (amp >= 0) t = t.Substring(0, amp);
                t = Uri.UnescapeDataString(t.Trim().TrimEnd('/'));
                if (t.Length < 20 || t.Length > 200) return;
                Directory.CreateDirectory(Config.DataDir);
                File.WriteAllText(FilePath, DateTime.UtcNow.Ticks + "\n" + t);
            }
            catch { }
        }

        /// <summary>The waiting pass (once), if it is less than 2 minutes old.</summary>
        public static string Take()
        {
            try
            {
                if (!File.Exists(FilePath)) return null;
                var lines = File.ReadAllText(FilePath).Split('\n');
                File.Delete(FilePath);
                long ticks;
                if (lines.Length < 2 || !long.TryParse(lines[0].Trim(), out ticks)) return null;
                if (DateTime.UtcNow.Ticks - ticks > TimeSpan.FromMinutes(2).Ticks) return null;
                return lines[1].Trim();
            }
            catch { return null; }
        }
    }

    /// <summary>Small JSON helpers (JavaScriptSerializer gives Dictionary / object[]).</summary>
    internal static class Json
    {
        private static readonly JavaScriptSerializer Ser = new JavaScriptSerializer { MaxJsonLength = 8 * 1024 * 1024 };

        public static Dictionary<string, object> Parse(string text)
        {
            return Ser.DeserializeObject(text) as Dictionary<string, object>;
        }

        public static string Write(object o) { return Ser.Serialize(o); }

        public static string Str(Dictionary<string, object> d, string key)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return null;
            return Convert.ToString(v, System.Globalization.CultureInfo.InvariantCulture);
        }

        public static long Long(Dictionary<string, object> d, string key)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return 0;
            try { return Convert.ToInt64(v, System.Globalization.CultureInfo.InvariantCulture); } catch { return 0; }
        }

        public static bool Bool(Dictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v is bool && (bool)v;
        }

        public static List<Dictionary<string, object>> Items(Dictionary<string, object> d, string key)
        {
            var outList = new List<Dictionary<string, object>>();
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return outList;
            var arr = v as IEnumerable;
            if (arr == null) return outList;
            foreach (var x in arr)
            {
                var item = x as Dictionary<string, object>;
                if (item != null) outList.Add(item);
            }
            return outList;
        }
    }
}
