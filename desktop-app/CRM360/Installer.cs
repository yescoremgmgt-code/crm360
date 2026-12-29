// v2.103: the app installs itself for the Windows user (no admin needed):
//   %LOCALAPPDATA%\CRM360App\CRM360.exe, starts with Windows (HKCU Run), a scheduled task that starts it again within
//   a minute if it was closed from Task Manager, a desktop shortcut — and removes the old PowerShell alert box.
using System;
using System.Diagnostics;
using System.IO;
using System.Management;
using System.Reflection;
using System.Threading;
using Microsoft.Win32;

namespace Crm360
{
    internal static class Installer
    {
        public static bool RunningFromInstallDir()
        {
            var me = Path.GetFullPath(Assembly.GetExecutingAssembly().Location);
            return string.Equals(me, Path.GetFullPath(Config.ExePath), StringComparison.OrdinalIgnoreCase);
        }

        /// <summary>First run from Downloads (or a newer copy): copy into place, set everything up, start it.</summary>
        public static void Install()
        {
            var me = Assembly.GetExecutingAssembly().Location;
            Directory.CreateDirectory(Config.InstallDir);
            Directory.CreateDirectory(Config.DataDir);
            QuitFlag.Set(TimeSpan.FromMinutes(2)); // keep the watchdog out while we swap the file
            StopOtherCopies();
            for (int i = 0; i < 10; i++)
            {
                try { File.Copy(me, Config.ExePath, true); break; }
                catch (IOException) { Thread.Sleep(700); }
            }
            Setup(true);
            QuitFlag.Clear();
            Process.Start(new ProcessStartInfo(Config.ExePath, "--startup") { UseShellExecute = true, WorkingDirectory = Config.InstallDir });
        }

        /// <summary>Makes sure it starts with Windows and the watchdog task exists (repairs them quietly).</summary>
        public static void Setup(bool full)
        {
            RegisterLink();
            try
            {
                using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
                    k.SetValue(Config.RunValue, "\"" + Config.ExePath + "\" --startup");
            }
            catch (Exception ex) { Log.Write("Run key: " + ex.Message); }

            if (full || RunHidden("schtasks.exe", "/Query /TN \"" + Config.TaskName + "\"") != 0)
            {
                int rc = RunHidden("schtasks.exe", "/Create /F /SC MINUTE /MO 1 /TN \"" + Config.TaskName + "\" /TR \"\\\"" + Config.ExePath + "\\\" --watchdog\"");
                Log.Write("Watchdog task created (code " + rc + ")");
            }
            if (full)
            {
                RemoveOldAlertBox();
                MakeShortcut(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory));
                MakeShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs)));
            }
        }

        /// <summary>v1.0.1: crm360://login?t=… links (one-click login from a logged-in browser) open this app.</summary>
        private static void RegisterLink()
        {
            try
            {
                using (var k = Registry.CurrentUser.CreateSubKey(@"Software\Classes\crm360"))
                {
                    k.SetValue("", "URL:CRM 360");
                    k.SetValue("URL Protocol", "");
                    using (var icon = k.CreateSubKey("DefaultIcon")) icon.SetValue("", "\"" + Config.ExePath + "\",0");
                    using (var cmd = k.CreateSubKey(@"shell\open\command")) cmd.SetValue("", "\"" + Config.ExePath + "\" \"%1\"");
                }
            }
            catch (Exception ex) { Log.Write("crm360:// link: " + ex.Message); }
        }

        /// <summary>CRM360.exe --uninstall: no more start with Windows, no watchdog, app closed.</summary>
        public static void Uninstall()
        {
            QuitFlag.Set(TimeSpan.FromDays(3650));
            try
            {
                using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true))
                    if (k != null) k.DeleteValue(Config.RunValue, false);
            }
            catch { }
            RunHidden("schtasks.exe", "/Delete /F /TN \"" + Config.TaskName + "\"");
            try { Registry.CurrentUser.DeleteSubKeyTree(@"Software\Classes\crm360", false); } catch { }
            foreach (var dir in new[] { Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),
                                        Environment.GetFolderPath(Environment.SpecialFolder.Programs) })
            {
                try { File.Delete(Path.Combine(dir, Config.AppName + ".lnk")); } catch { }
            }
            StopOtherCopies();
        }

        public static void StopOtherCopies()
        {
            var mine = Process.GetCurrentProcess().Id;
            foreach (var p in Process.GetProcessesByName("CRM360"))
            {
                try
                {
                    if (p.Id != mine) { p.Kill(); p.WaitForExit(5000); }
                }
                catch { }
            }
        }

        public static int RunHidden(string file, string args)
        {
            try
            {
                var psi = new ProcessStartInfo(file, args)
                {
                    UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
                    RedirectStandardOutput = true, RedirectStandardError = true
                };
                using (var p = Process.Start(psi))
                {
                    p.StandardOutput.ReadToEnd();
                    p.StandardError.ReadToEnd();
                    p.WaitForExit(20000);
                    return p.ExitCode;
                }
            }
            catch (Exception ex)
            {
                Log.Write(file + " " + args + ": " + ex.Message);
                return -1;
            }
        }

        /// <summary>The v2.72 PowerShell box (CRM360-Alerts.ps1) is replaced by this app.</summary>
        private static void RemoveOldAlertBox()
        {
            try
            {
                using (var q = new ManagementObjectSearcher("SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name = 'powershell.exe' OR Name = 'pwsh.exe'"))
                {
                    foreach (ManagementObject mo in q.Get())
                    {
                        var cmd = Convert.ToString(mo["CommandLine"]) ?? "";
                        if (cmd.IndexOf("CRM360-Alerts", StringComparison.OrdinalIgnoreCase) < 0) continue;
                        try { Process.GetProcessById(Convert.ToInt32(mo["ProcessId"])).Kill(); } catch { }
                    }
                }
            }
            catch (Exception ex) { Log.Write("Old box stop: " + ex.Message); }
            try
            {
                var lnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup), "CRM 360 Desktop alerts.lnk");
                if (File.Exists(lnk)) File.Delete(lnk);
            }
            catch { }
            try
            {
                var old = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CRM360Alerts");
                if (Directory.Exists(old)) Directory.Delete(old, true);
            }
            catch { }
        }

        private static void MakeShortcut(string folder)
        {
            try
            {
                var t = Type.GetTypeFromProgID("WScript.Shell");
                if (t == null) return;
                var shell = Activator.CreateInstance(t);
                var lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell,
                                         new object[] { Path.Combine(folder, Config.AppName + ".lnk") });
                var lt = lnk.GetType();
                lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { Config.ExePath });
                lt.InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { "--show" });
                lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { Config.InstallDir });
                lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { Config.ExePath + ",0" });
                lt.InvokeMember("Description", BindingFlags.SetProperty, null, lnk, new object[] { "Yes Print CRM 360" });
                lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
            }
            catch (Exception ex) { Log.Write("Shortcut: " + ex.Message); }
        }
    }
}
