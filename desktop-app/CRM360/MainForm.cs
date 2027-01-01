// v2.103 (Boss, 29 Dec 2026): the CRM window, the tray icon, the alert feed and self-update.
// ✕ and Alt+F4 only hide the window (the app keeps running in the tray). Only the Boss, Satish Sir and Lallan Sir
// get "Quit" in the tray menu.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace Crm360
{
    internal sealed class MainForm : Form
    {
        private readonly WebView2 _web = new WebView2();
        private readonly NotifyIcon _tray = new NotifyIcon();
        private readonly ToolStripMenuItem _quitItem = new ToolStripMenuItem("Quit CRM 360");
        private readonly ToolStripMenuItem _statusItem = new ToolStripMenuItem("Starting…") { Enabled = false };
        private readonly System.Windows.Forms.Timer _poll = new System.Windows.Forms.Timer { Interval = 15000 };
        private readonly System.Windows.Forms.Timer _ring = new System.Windows.Forms.Timer { Interval = 6000 };
        private readonly Dictionary<string, AlertForm> _alerts = new Dictionary<string, AlertForm>();
        private readonly Dictionary<string, DateTime> _snoozed = new Dictionary<string, DateTime>();
        private readonly HashSet<string> _forgotten = new HashSet<string>();
        private EventWaitHandle _showEvent;
        private bool _webReady;
        private bool _allowExit;
        private bool _canQuit;
        private bool _polling;
        private bool _linking;
        private bool _hideTipShown;
        private bool _updating;
        private string _lastSession;
        private DateTime _nextVersionCheck = DateTime.UtcNow.AddSeconds(10);
        private bool _firstPageChecked;

        public MainForm()
        {
            Text = Config.AppName;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            ClientSize = new Size(1280, 800);
            StartPosition = FormStartPosition.CenterScreen;
            WindowState = FormWindowState.Maximized;
            MinimumSize = new Size(800, 560);

            _web.Dock = DockStyle.Fill;
            Controls.Add(_web);

            var menu = new ContextMenuStrip();
            menu.Items.Add(_statusItem);
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Open CRM 360", null, (s, e) => ShowMain());
            menu.Items.Add("Check for alerts now", null, async (s, e) => await Poll());
            menu.Items.Add("Reload the CRM", null, (s, e) => { if (_webReady) _web.CoreWebView2.Reload(); ShowMain(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add(_quitItem);
            _quitItem.Click += (s, e) => QuitApp();
            _quitItem.Enabled = false;
            _quitItem.ToolTipText = "Only the Boss, Satish Sir and Lallan Sir can quit CRM 360.";
            _tray.ContextMenuStrip = menu;
            _tray.Icon = Icon ?? SystemIcons.Application;
            _tray.Text = Config.AppName;
            _tray.Visible = true;
            _tray.DoubleClick += (s, e) => ShowMain();
            _tray.BalloonTipClicked += (s, e) => ShowMain();

            _poll.Tick += async (s, e) => await Poll();
            _ring.Tick += (s, e) => RingCalls();

            _showEvent = new EventWaitHandle(false, EventResetMode.AutoReset, Program.ShowEventName);
            var t = new Thread(() =>
            {
                while (true)
                {
                    try
                    {
                        _showEvent.WaitOne();
                        if (IsDisposed) return;
                        BeginInvoke(new Action(ShowMain));
                    }
                    catch { return; }
                }
            }) { IsBackground = true, Name = "show-listener" };
            t.Start();
        }

        protected override async void OnShown(EventArgs e)
        {
            base.OnShown(e);
            await InitWeb();
            _poll.Start();
            _ring.Start();
            await Poll();
        }

        private async Task InitWeb()
        {
            try
            {
                try { CoreWebView2Environment.SetLoaderDllFolderPath(Config.InstallDir); } catch { }
                var opts = new CoreWebView2EnvironmentOptions("--autoplay-policy=no-user-gesture-required");
                var env = await CoreWebView2Environment.CreateAsync(null, Config.WebDataDir, opts);
                await _web.EnsureCoreWebView2Async(env);
                _web.CoreWebView2.Settings.IsStatusBarEnabled = false;
                _web.CoreWebView2.DocumentTitleChanged += (s, a) =>
                {
                    var t = _web.CoreWebView2.DocumentTitle;
                    Text = string.IsNullOrEmpty(t) ? Config.AppName : t;
                };
                _web.CoreWebView2.NavigationCompleted += async (s, a) => await AfterFirstPage();
                _webReady = true;
                var pass = Handoff.Take();
                _web.CoreWebView2.Navigate(pass != null ? LoginUrl(pass) : Config.Server + "/");
            }
            catch (WebView2RuntimeNotFoundException)
            {
                Log.Write("WebView2 runtime missing");
                if (MessageBox.Show(this, "This PC needs the free Microsoft Edge WebView2 Runtime to show the CRM.\n\nOpen the download page now?",
                                    Config.AppName, MessageBoxButtons.YesNo, MessageBoxIcon.Warning) == DialogResult.Yes)
                    Process.Start(new ProcessStartInfo("https://go.microsoft.com/fwlink/p/?LinkId=2124703") { UseShellExecute = true });
            }
            catch (Exception ex)
            {
                Log.Write("WebView2 start: " + ex);
                MessageBox.Show(this, "The CRM window could not start:\n\n" + ex.Message, Config.AppName, MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        // ------------------------------------------------------------------------- window

        private static string LoginUrl(string pass)
        {
            return Config.Server + "/api/auth/app-login?t=" + Uri.EscapeDataString(pass);
        }

        /// <summary>v1.0.1: first start with nobody logged in → open the normal browser at /app-login, which hands a
        /// one-time pass back to the app (crm360://login) — no password to type.</summary>
        private async Task AfterFirstPage()
        {
            if (_firstPageChecked) return;
            _firstPageChecked = true;
            try
            {
                if (await SessionCookie() != null) return;
                var asked = Path.Combine(Config.DataDir, "browser-login-asked.txt");
                if (File.Exists(asked)) return;
                Directory.CreateDirectory(Config.DataDir);
                File.WriteAllText(asked, DateTime.Now.ToString("s"));
                Process.Start(new ProcessStartInfo(Config.Server + "/app-login") { UseShellExecute = true });
            }
            catch (Exception ex) { Log.Write("Browser login: " + ex.Message); }
        }

        public void ShowMain()
        {
            var pass = Handoff.Take();
            if (pass != null && _webReady) _web.CoreWebView2.Navigate(LoginUrl(pass));
            if (!Visible) Show();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Maximized;
            Activate();
            Native.SetForegroundWindow(Handle);
        }

        public void OpenLink(string link)
        {
            ShowMain();
            if (_webReady && !string.IsNullOrEmpty(link))
                _web.CoreWebView2.Navigate(link.StartsWith("http") ? link : Config.Server + link);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (!_allowExit && (e.CloseReason == CloseReason.UserClosing || e.CloseReason == CloseReason.TaskManagerClosing))
            {
                e.Cancel = true;
                Hide();
                if (!_hideTipShown)
                {
                    _hideTipShown = true;
                    _tray.ShowBalloonTip(5000, Config.AppName, "CRM 360 keeps running here, so new-order alerts still reach you. Double-click this icon to open it.", ToolTipIcon.Info);
                }
                return;
            }
            base.OnFormClosing(e);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            _tray.Visible = false;
            _tray.Dispose();
            base.OnFormClosed(e);
        }

        private void QuitApp()
        {
            if (!_canQuit)
            {
                MessageBox.Show(this, "Only the Boss, Satish Sir and Lallan Sir can quit CRM 360.", Config.AppName, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            if (MessageBox.Show("Quit CRM 360?\n\nYou won't get new-order pop-ups until it starts again (next time Windows starts, or from the CRM 360 shortcut).",
                                Config.AppName, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            QuitFlag.Set(TimeSpan.FromHours(16));
            ExitNow();
        }

        private void ExitNow()
        {
            _allowExit = true;
            _poll.Stop();
            _ring.Stop();
            foreach (var f in new List<AlertForm>(_alerts.Values)) { try { f.CloseNow(); } catch { } }
            _alerts.Clear();
            Application.Exit();
        }

        // ------------------------------------------------------------------------- alerts

        public void Snooze(string key, TimeSpan forHowLong)
        {
            _snoozed[key] = DateTime.UtcNow.Add(forHowLong);
            _alerts.Remove(key);
        }

        /// <summary>The call was logged from the pop-up: don't show it again even if the next check is a little behind.</summary>
        public void Forget(string key)
        {
            _forgotten.Add(key);
            _alerts.Remove(key);
        }

        private void RingCalls()
        {
            foreach (var f in _alerts.Values)
                if (!f.Done && f.Info.Kind == "call") { f.Ring(); break; } // one sound, every 6 seconds
        }

        private async Task<string> Token()
        {
            var token = TokenStore.Load();
            string session = await SessionCookie();
            if (session != null && (token == null || session != _lastSession))
            {
                // logged in inside the app (or someone else logged in): link this PC to that person
                var linked = await Link();
                if (linked != null) { token = linked; _lastSession = session; }
            }
            else if (session != null) _lastSession = session;
            return token;
        }

        private async Task<string> SessionCookie()
        {
            if (!_webReady) return null;
            try
            {
                var cookies = await _web.CoreWebView2.CookieManager.GetCookiesAsync(Config.Server);
                foreach (var c in cookies)
                    if (c.Name.EndsWith("_session", StringComparison.OrdinalIgnoreCase) && !string.IsNullOrEmpty(c.Value)) return c.Value;
            }
            catch (Exception ex) { Log.Write("Cookies: " + ex.Message); }
            return null;
        }

        private async Task<string> Link()
        {
            if (_linking || !_webReady) return null;
            _linking = true;
            try
            {
                string session = null, csrf = null, sessionName = null, csrfName = null;
                var cookies = await _web.CoreWebView2.CookieManager.GetCookiesAsync(Config.Server);
                foreach (var c in cookies)
                {
                    if (c.Name.EndsWith("_session", StringComparison.OrdinalIgnoreCase)) { session = c.Value; sessionName = c.Name; }
                    else if (c.Name.EndsWith("_csrf", StringComparison.OrdinalIgnoreCase)) { csrf = c.Value; csrfName = c.Name; }
                }
                if (string.IsNullOrEmpty(session)) return null;
                var headers = new Dictionary<string, string>
                {
                    { "Cookie", sessionName + "=" + session + (csrf != null ? "; " + csrfName + "=" + csrf : "") }
                };
                if (csrf != null) headers["X-CSRF-Token"] = csrf;
                var r = await Api.Send(HttpMethod.Post, "/api/me/desktop-devices",
                                       new Dictionary<string, object> { { "name", "App · " + Environment.MachineName } }, headers);
                if (!r.Ok)
                {
                    Log.Write("Link failed: " + r.Status + " " + r.ErrorMessage);
                    return null;
                }
                var code = Json.Str(r.Json, "code");
                if (string.IsNullOrEmpty(code)) return null;
                TokenStore.Save(code);
                Log.Write("Linked this PC");
                return code;
            }
            catch (Exception ex)
            {
                Log.Write("Link: " + ex.Message);
                return null;
            }
            finally { _linking = false; }
        }

        private async Task Poll()
        {
            if (_polling || _updating) return;
            _polling = true;
            try
            {
                var token = await Token();
                if (token == null)
                {
                    SetStatus("Log in to the CRM in this window to get alerts");
                    return;
                }
                var r = await Api.WithToken(HttpMethod.Get, "/api/desktop/alerts", token);
                if (r.Status == 401 || r.Status == 403)
                {
                    TokenStore.Clear();
                    _lastSession = null;
                    SetStatus("Linking again… (log in to the CRM in this window if asked)");
                    return;
                }
                if (!r.Ok)
                {
                    SetStatus(r.Status == 0 ? "No internet / CRM not reachable — retrying" : "CRM error " + r.Status + " — retrying");
                    return;
                }
                var d = r.Json;
                if (d == null) return;
                _canQuit = Json.Bool(d, "can_quit");
                _quitItem.Enabled = _canQuit;
                _quitItem.Text = _canQuit ? "Quit CRM 360" : "Quit (only Boss / Satish Sir / Lallan Sir)";
                SetStatus("Connected as " + (Json.Str(d, "name") ?? "?") + " · v" + Config.VersionText);
                Sync(d);
                // v1.0.2: the server says its newest app version in every check (every 15 s), so a new version is
                // picked up within seconds; after a failed try, wait 2 minutes before trying again
                var latest = Json.Str(d, "app_version");
                if (IsNewer(latest) && DateTime.UtcNow >= _nextVersionCheck)
                {
                    _nextVersionCheck = DateTime.UtcNow.AddMinutes(2);
                    await CheckUpdate(latest);
                }
            }
            catch (Exception ex) { Log.Write("Poll: " + ex); }
            finally { _polling = false; }
        }

        private void SetStatus(string s)
        {
            _statusItem.Text = s;
            var tip = Config.AppName + " — " + s;
            _tray.Text = tip.Length > 63 ? tip.Substring(0, 63) : tip;
        }

        private void Sync(Dictionary<string, object> d)
        {
            bool office = Json.Bool(d, "office_open");
            var want = new List<AlertInfo>();
            foreach (var c in Json.Items(d, "calls"))
                want.Add(new AlertInfo
                {
                    Key = "call:" + Json.Long(c, "order_id"), Kind = "call", OrderId = Json.Long(c, "order_id"),
                    Code = Json.Str(c, "order_code"), Customer = Json.Str(c, "customer"), Company = Json.Str(c, "company"),
                    Phone = Json.Str(c, "phone"), SecondsLeft = Json.Long(c, "seconds_left"), Link = Json.Str(c, "link")
                });
            foreach (var c in Json.Items(d, "escalations"))
                want.Add(new AlertInfo
                {
                    Key = "missed:" + Json.Long(c, "order_id"), Kind = "missed", OrderId = Json.Long(c, "order_id"),
                    Code = Json.Str(c, "order_code"), Customer = Json.Str(c, "customer"), Phone = Json.Str(c, "phone"),
                    Designer = Json.Str(c, "designer"), DesignerPhone = Json.Str(c, "designer_phone"),
                    LateMinutes = Json.Long(c, "late_minutes"), Link = Json.Str(c, "link")
                });
            foreach (var c in Json.Items(d, "approvals"))
                want.Add(new AlertInfo
                {
                    Key = "approval:" + Json.Long(c, "order_id"), Kind = "approval", OrderId = Json.Long(c, "order_id"),
                    Code = Json.Str(c, "order_code"), Customer = Json.Str(c, "customer"), Designer = Json.Str(c, "designer"),
                    WaitingMinutes = Json.Long(c, "waiting_minutes"), Images = Json.Long(c, "images"), Link = Json.Str(c, "link")
                });
            foreach (var c in Json.Items(d, "payments")) // v2.116: Boss / Satish Sir — verify a payment
                want.Add(new AlertInfo
                {
                    Key = "payment:" + Json.Long(c, "order_id"), Kind = "payment", OrderId = Json.Long(c, "order_id"),
                    Code = Json.Str(c, "order_code"), Customer = Json.Str(c, "customer"), Amount = Json.Str(c, "amount"),
                    Count = Json.Long(c, "count"), Modes = Json.Str(c, "modes"), AddedBy = Json.Str(c, "added_by"),
                    Manual = Json.Bool(c, "manual"), WaitingMinutes = Json.Long(c, "waiting_minutes"), Link = Json.Str(c, "link")
                });

            var keys = new HashSet<string>();
            var now = DateTime.UtcNow;
            foreach (var a in want)
            {
                keys.Add(a.Key);
                DateTime until;
                if (_snoozed.TryGetValue(a.Key, out until) && now < until) continue;
                if (_forgotten.Contains(a.Key)) continue;
                AlertForm f;
                if (_alerts.TryGetValue(a.Key, out f) && !f.IsDisposed && !f.Done)
                {
                    f.SetInfo(a, office);
                    continue;
                }
                f = new AlertForm(this, a, _alerts.Count);
                _alerts[a.Key] = f;
                f.FormClosed += (s, e) => { AlertForm x; if (_alerts.TryGetValue(a.Key, out x) && x == s) _alerts.Remove(a.Key); };
                f.Show();
            }
            // gone from the CRM (call logged, approved, …): close the pop-up
            foreach (var k in new List<string>(_alerts.Keys))
            {
                if (keys.Contains(k)) continue;
                var f = _alerts[k];
                _alerts.Remove(k);
                try { f.CloseNow(); } catch { }
            }
            _forgotten.IntersectWith(keys);
            foreach (var k in new List<string>(_snoozed.Keys))
                if (!keys.Contains(k) || _snoozed[k] < now) _snoozed.Remove(k);
        }

        // ------------------------------------------------------------------------- self-update

        private static bool IsNewer(string latest)
        {
            if (string.IsNullOrEmpty(latest)) return false;
            Version v;
            if (!Version.TryParse(latest, out v)) return false;
            var mine = Config.AppVersion;
            return new Version(v.Major, v.Minor, Math.Max(v.Build, 0)) > new Version(mine.Major, mine.Minor, Math.Max(mine.Build, 0));
        }

        private async Task CheckUpdate(string latest)
        {
            try
            {
                if (!IsNewer(latest)) return;
                foreach (var f in _alerts.Values) if (!f.Done && f.Info.Kind == "call") return; // not in the middle of a call alert
                Log.Write("Updating to v" + latest);
                var bytes = await Api.Download("/api/desktop/app/CRM360.exe");
                if (bytes == null || bytes.Length < 20000 || bytes[0] != (byte)'M' || bytes[1] != (byte)'Z')
                {
                    Log.Write("Update download failed");
                    return;
                }
                var tmp = Path.Combine(Config.InstallDir, "CRM360.new.exe");
                File.WriteAllBytes(tmp, bytes);
                var cmd = Path.Combine(Config.InstallDir, "update.cmd");
                int pid = Process.GetCurrentProcess().Id;
                File.WriteAllText(cmd,
                    "@echo off\r\n" +
                    ":wait\r\n" +
                    "timeout /t 1 /nobreak >nul\r\n" +
                    "tasklist /fi \"PID eq " + pid + "\" | find \"" + pid + "\" >nul && goto wait\r\n" +
                    "move /y \"" + tmp + "\" \"" + Config.ExePath + "\" >nul\r\n" +
                    "start \"\" \"" + Config.ExePath + "\" --startup\r\n" +
                    "del \"%~f0\"\r\n");
                QuitFlag.Set(TimeSpan.FromMinutes(3)); // the watchdog waits while the file is swapped
                _updating = true;
                Process.Start(new ProcessStartInfo("cmd.exe", "/c \"" + cmd + "\"")
                {
                    UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden, WorkingDirectory = Config.InstallDir
                });
                ExitNow();
            }
            catch (Exception ex)
            {
                _updating = false;
                Log.Write("Update: " + ex.Message);
            }
        }
    }
}
