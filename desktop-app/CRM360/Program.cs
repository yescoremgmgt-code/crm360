// v2.103 (Boss, 29 Dec 2026): CRM 360 Windows app — start-up.
//   CRM360.exe              first run from Downloads: installs itself and starts; later: shows the window
//   CRM360.exe --startup    started by Windows at login (clears a Quit)
//   CRM360.exe --watchdog   started every minute by Task Scheduler: starts the app if it isn't running
//   CRM360.exe --uninstall  removes start-with-Windows and the watchdog, closes the app
using System;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Threading;
using System.Windows.Forms;

namespace Crm360
{
    internal static class Program
    {
        public const string MutexName = "Local\\CRM360App.Running";
        public const string ShowEventName = "Local\\CRM360App.Show";

        [STAThread]
        private static void Main(string[] args)
        {
            AppDomain.CurrentDomain.AssemblyResolve += Embedded.Resolve;
            try { Start(args); }
            catch (Exception ex)
            {
                Log.Write("Start failed: " + ex);
                MessageBox.Show("CRM 360 could not start:\n\n" + ex.Message, Config.AppName, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        [MethodImpl(MethodImplOptions.NoInlining)]
        private static void Start(string[] args)
        {
            bool watchdog = args.Contains("--watchdog");
            bool startup = args.Contains("--startup");
            // v1.0.1: opened from the browser with crm360://login?t=… (one-click login)
            var link = args.FirstOrDefault(a => a.StartsWith("crm360:", StringComparison.OrdinalIgnoreCase));
            if (link != null) Handoff.Save(link);

            if (args.Contains("--uninstall"))
            {
                Installer.Uninstall();
                MessageBox.Show("CRM 360 will no longer start with Windows. You can delete the CRM 360 shortcut.",
                                Config.AppName, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }

            if (!Installer.RunningFromInstallDir())
            {
                if (watchdog) return;
                Installer.Install();
                return;
            }

            bool created;
            using (var mutex = new Mutex(true, MutexName, out created))
            {
                if (!created)
                {
                    // already running: a double-click on the shortcut brings the window up
                    if (!watchdog && (!startup || link != null))
                    {
                        try { using (var ev = EventWaitHandle.OpenExisting(ShowEventName)) ev.Set(); } catch { }
                    }
                    return;
                }
                if (watchdog && QuitFlag.Active()) return;
                if (startup || link != null) QuitFlag.Clear();

                Embedded.Extract(Config.InstallDir);
                Installer.Setup(false);
                Log.Write("Started v" + Config.VersionText + (watchdog ? " by the watchdog" : startup ? " with Windows" : ""));

                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                RunApp();
                GC.KeepAlive(mutex);
            }
        }

        [MethodImpl(MethodImplOptions.NoInlining)]
        private static void RunApp()
        {
            // separate method: WebView2 types are only touched after the DLLs were written next to the .exe
            Application.Run(new MainForm());
        }
    }
}
