// v2.103 (Boss, 29 Dec 2026): the big pop-ups. They stay on top of every program.
//   call     — designer: a new order waiting for its first call. Repeating sound and a 30-minute countdown (office
//              hours). It closes only when the call is logged (Connected / Not connected here, or anything in the CRM).
//   missed   — Boss / management: a designer missed the call deadline.
//   approval — Lallan Sir / Boss: a final copy waiting for approval.
//   payment  — v2.116 (app 1.0.3): Boss / Satish Sir: a payment was uploaded — verify it.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Media;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Crm360
{
    internal sealed class AlertInfo
    {
        public string Key;
        public string Kind;
        public long OrderId;
        public string Code;
        public string Customer;
        public string Company;
        public string Phone;
        public long SecondsLeft;
        public string Link;
        public string Designer;
        public string DesignerPhone;
        public long LateMinutes;
        public long WaitingMinutes;
        public long Images;
        public string Amount;   // v2.116: payment pop-up
        public long Count;
        public string Modes;
        public string AddedBy;
        public bool Manual;
    }

    internal static class Sound
    {
        private static byte[] _wav;

        private static byte[] Make()
        {
            const int rate = 22050;
            var tones = new[] { new[] { 988.0, 0.18 }, new[] { 0.0, 0.05 }, new[] { 1319.0, 0.22 }, new[] { 0.0, 0.08 }, new[] { 988.0, 0.18 }, new[] { 0.0, 0.05 }, new[] { 1319.0, 0.30 } };
            var samples = new List<short>();
            foreach (var t in tones)
            {
                int n = (int)(rate * t[1]);
                for (int i = 0; i < n; i++)
                {
                    double env = Math.Min(1.0, Math.Min(i, n - i) / (rate * 0.01));
                    double v = t[0] <= 0 ? 0 : Math.Sin(2 * Math.PI * t[0] * i / rate) * 0.55 * env;
                    samples.Add((short)(v * short.MaxValue));
                }
            }
            using (var ms = new MemoryStream())
            using (var w = new BinaryWriter(ms))
            {
                int data = samples.Count * 2;
                w.Write(new[] { 'R', 'I', 'F', 'F' }); w.Write(36 + data); w.Write(new[] { 'W', 'A', 'V', 'E' });
                w.Write(new[] { 'f', 'm', 't', ' ' }); w.Write(16); w.Write((short)1); w.Write((short)1);
                w.Write(rate); w.Write(rate * 2); w.Write((short)2); w.Write((short)16);
                w.Write(new[] { 'd', 'a', 't', 'a' }); w.Write(data);
                foreach (var s in samples) w.Write(s);
                w.Flush();
                return ms.ToArray();
            }
        }

        public static void Play()
        {
            try
            {
                if (_wav == null) _wav = Make();
                var p = new SoundPlayer(new MemoryStream(_wav));
                p.Play();
            }
            catch { try { SystemSounds.Exclamation.Play(); } catch { } }
        }
    }

    internal static class Native
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct FLASHWINFO
        {
            public uint cbSize;
            public IntPtr hwnd;
            public uint dwFlags;
            public uint uCount;
            public uint dwTimeout;
        }

        [DllImport("user32.dll")]
        private static extern bool FlashWindowEx(ref FLASHWINFO pwfi);

        [DllImport("user32.dll")]
        public static extern bool SetForegroundWindow(IntPtr hWnd);

        public static void Flash(IntPtr hwnd)
        {
            try
            {
                var f = new FLASHWINFO { cbSize = (uint)Marshal.SizeOf(typeof(FLASHWINFO)), hwnd = hwnd, dwFlags = 3 | 12, uCount = uint.MaxValue, dwTimeout = 0 };
                FlashWindowEx(ref f);
            }
            catch { }
        }
    }

    internal sealed class AlertForm : Form
    {
        private readonly MainForm _main;
        public AlertInfo Info;
        public bool Done;
        private bool _officeOpen = true;
        private readonly Timer _tick = new Timer { Interval = 1000 };
        private int _secs;
        private readonly Label _title = new Label();
        private readonly Label _who = new Label();
        private readonly Label _line2 = new Label();
        private readonly TextBox _phone = new TextBox();
        private readonly Label _count = new Label();
        private readonly TextBox _remark = new TextBox();
        private readonly Label _status = new Label();
        private readonly Button _ok = new Button();
        private readonly Button _no = new Button();
        private readonly Button _open = new Button();
        private readonly Button _later = new Button();

        public AlertForm(MainForm main, AlertInfo info, int index)
        {
            _main = main;
            Info = info;
            bool call = info.Kind == "call";
            bool payment = info.Kind == "payment";
            Text = call ? "NEW ORDER — call the client" : info.Kind == "missed" ? "Missed client call" : payment ? "Verify payment" : "Final copy to approve";
            Icon = main.Icon;
            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            ControlBox = false;
            MaximizeBox = false;
            MinimizeBox = false;
            TopMost = true;
            ShowInTaskbar = true;
            StartPosition = FormStartPosition.Manual;
            ClientSize = new Size(560, call ? 430 : payment ? 330 : 300);
            BackColor = Color.White;
            Font = new Font("Segoe UI", 10f);

            var head = new Panel { Dock = DockStyle.Top, Height = 58, BackColor = call ? Color.FromArgb(220, 38, 38) : info.Kind == "missed" ? Color.FromArgb(153, 27, 27) : payment ? Color.FromArgb(4, 120, 87) : Color.FromArgb(67, 56, 202) };
            _title.Dock = DockStyle.Fill;
            _title.ForeColor = Color.White;
            _title.Font = new Font("Segoe UI", 15f, FontStyle.Bold);
            _title.TextAlign = ContentAlignment.MiddleLeft;
            _title.Padding = new Padding(16, 0, 0, 0);
            _title.Text = call ? "NEW ORDER — CALL THE CLIENT NOW" : info.Kind == "missed" ? "MISSED CLIENT CALL" : payment ? "₹  PAYMENT UPLOADED — VERIFY IT" : "FINAL COPY TO APPROVE";
            head.Controls.Add(_title);
            Controls.Add(head);

            int y = 72;
            _who.SetBounds(18, y, 524, 30);
            _who.Font = new Font("Segoe UI", 14f, FontStyle.Bold);
            _who.AutoEllipsis = true;
            Controls.Add(_who);
            y += 32;
            _line2.SetBounds(18, y, 524, 24);
            _line2.ForeColor = Color.FromArgb(71, 85, 105);
            _line2.AutoEllipsis = true;
            Controls.Add(_line2);
            y += 28;

            if (call)
            {
                _phone.SetBounds(18, y, 300, 40);
                _phone.Font = new Font("Segoe UI", 20f, FontStyle.Bold);
                _phone.ReadOnly = true;
                _phone.BorderStyle = BorderStyle.None;
                _phone.BackColor = Color.White;
                Controls.Add(_phone);
                _count.SetBounds(330, y - 6, 212, 52);
                _count.Font = new Font("Segoe UI", 26f, FontStyle.Bold);
                _count.TextAlign = ContentAlignment.MiddleRight;
                Controls.Add(_count);
                y += 54;
                var lbl = new Label { Text = "What did the client say? (needed)", ForeColor = Color.FromArgb(71, 85, 105) };
                lbl.SetBounds(18, y, 524, 20);
                Controls.Add(lbl);
                y += 22;
                _remark.SetBounds(18, y, 524, 56);
                _remark.Multiline = true;
                _remark.MaxLength = 1000;
                _remark.Font = new Font("Segoe UI", 11f);
                Controls.Add(_remark);
                y += 66;
                StyleButton(_ok, "✓  Connected", Color.FromArgb(5, 150, 105), 18, y, 172);
                StyleButton(_no, "✗  Not connected", Color.FromArgb(217, 119, 6), 196, y, 172);
                StyleButton(_open, "Open order", Color.FromArgb(30, 58, 138), 374, y, 168);
                _ok.Click += async (s, e) => await LogCall("connected");
                _no.Click += async (s, e) => await LogCall("not_connected");
                _open.Click += (s, e) => { _main.OpenLink(Info.Link); _main.Snooze(Info.Key, TimeSpan.FromMinutes(2)); CloseNow(); };
                y += 52;
                _tick.Tick += (s, e) => TickDown();
                _tick.Start();
            }
            else if (payment)
            {
                // the amount, big
                _count.SetBounds(18, y, 524, 44);
                _count.Font = new Font("Segoe UI", 22f, FontStyle.Bold);
                _count.ForeColor = Color.FromArgb(4, 120, 87);
                Controls.Add(_count);
                y += 50;
                StyleButton(_open, "Open & verify", Color.FromArgb(4, 120, 87), 18, y + 10, 200);
                StyleButton(_later, "Remind me in 10 min", Color.FromArgb(100, 116, 139), 226, y + 10, 200);
                _open.Click += (s, e) => { _main.OpenLink(Info.Link); _main.Snooze(Info.Key, TimeSpan.FromMinutes(10)); CloseNow(); };
                _later.Click += (s, e) => { _main.Snooze(Info.Key, TimeSpan.FromMinutes(10)); CloseNow(); };
                y += 62;
            }
            else
            {
                StyleButton(_open, "Open order", Color.FromArgb(30, 58, 138), 18, y + 10, 200);
                StyleButton(_later, "Remind me in 10 min", Color.FromArgb(100, 116, 139), 226, y + 10, 200);
                _open.Click += (s, e) => { _main.OpenLink(Info.Link); _main.Snooze(Info.Key, TimeSpan.FromMinutes(10)); CloseNow(); };
                _later.Click += (s, e) => { _main.Snooze(Info.Key, TimeSpan.FromMinutes(10)); CloseNow(); };
                y += 62;
            }
            _status.SetBounds(18, y, 524, 40);
            _status.ForeColor = Color.FromArgb(185, 28, 28);
            Controls.Add(_status);

            ResumeLayout(false);
            var area = Screen.PrimaryScreen.WorkingArea;
            int off = Math.Min(index, 6) * 28;
            Location = new Point(Math.Max(area.Left, area.Left + (area.Width - Width) / 2 + off), Math.Max(area.Top, area.Top + (area.Height - Height) / 2 + off));
            SetInfo(info, _officeOpen);
        }

        private void StyleButton(Button b, string text, Color color, int x, int y, int w)
        {
            b.Text = text;
            b.SetBounds(x, y, w, 44);
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderSize = 0;
            b.BackColor = color;
            b.ForeColor = Color.White;
            b.Font = new Font("Segoe UI", 11f, FontStyle.Bold);
            b.Cursor = Cursors.Hand;
            Controls.Add(b);
        }

        public void SetInfo(AlertInfo info, bool officeOpen)
        {
            Info = info;
            _officeOpen = officeOpen;
            if (info.Kind == "call")
            {
                _who.Text = info.Code + " · " + info.Customer;
                _line2.Text = string.IsNullOrEmpty(info.Company) ? "Call within 30 minutes (office hours)" : info.Company;
                _phone.Text = info.Phone ?? "";
                _secs = (int)info.SecondsLeft;
                ShowCount();
            }
            else if (info.Kind == "missed")
            {
                _who.Text = info.Code + " · " + info.Customer + (string.IsNullOrEmpty(info.Phone) ? "" : " · " + info.Phone);
                _line2.Text = "Designer " + info.Designer + (string.IsNullOrEmpty(info.DesignerPhone) ? "" : " (" + info.DesignerPhone + ")")
                              + " has not called — late by " + Minutes(info.LateMinutes);
            }
            else if (info.Kind == "payment")
            {
                _who.Text = info.Code + " · " + info.Customer;
                _line2.Text = (info.Count > 1 ? info.Count + " payments · " : "") + info.Modes + (info.Manual ? " (entered by hand, no screenshot)" : "")
                              + " · added by " + info.AddedBy + " · waiting " + Minutes(info.WaitingMinutes);
                _count.Text = info.Amount;
            }
            else
            {
                _who.Text = info.Code + " · " + info.Customer;
                _line2.Text = "From " + info.Designer + " · " + info.Images + " image(s) · waiting " + Minutes(info.WaitingMinutes);
            }
        }

        private static string Minutes(long m)
        {
            return m >= 60 ? (m / 60) + " h " + (m % 60) + " min" : m + " min";
        }

        private void TickDown()
        {
            if (_officeOpen) _secs--;
            ShowCount();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            if (!TopMost) TopMost = true;
        }

        private void ShowCount()
        {
            int s = Math.Abs(_secs);
            string t = (s / 60).ToString("00") + ":" + (s % 60).ToString("00");
            if (_secs < 0)
            {
                _count.Text = "LATE +" + t;
                _count.ForeColor = Color.FromArgb(185, 28, 28);
            }
            else
            {
                _count.Text = t;
                _count.ForeColor = _secs < 300 ? Color.FromArgb(220, 38, 38) : Color.FromArgb(15, 23, 42);
            }
        }

        private async System.Threading.Tasks.Task LogCall(string outcome)
        {
            var remark = (_remark.Text ?? "").Trim();
            if (remark.Length < 2)
            {
                _status.Text = "Write what the client said (at least 2 letters), then press the button.";
                _remark.Focus();
                return;
            }
            var token = TokenStore.Load();
            if (token == null) { _status.Text = "This PC isn't linked yet — open the CRM window and log in."; return; }
            _ok.Enabled = _no.Enabled = false;
            _status.ForeColor = Color.FromArgb(71, 85, 105);
            _status.Text = "Saving…";
            var r = await Api.WithToken(HttpMethod.Post, "/api/desktop/orders/" + Info.OrderId + "/call", token,
                                        new Dictionary<string, object> { { "outcome", outcome }, { "remarks", remark } });
            if (r.Ok)
            {
                _main.Forget(Info.Key);
                CloseNow();
                return;
            }
            _ok.Enabled = _no.Enabled = true;
            _status.ForeColor = Color.FromArgb(185, 28, 28);
            _status.Text = "Not saved: " + r.ErrorMessage;
        }

        public void CloseNow()
        {
            Done = true;
            _tick.Stop();
            Close();
        }

        public void Ring()
        {
            Sound.Play();
            if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
            TopMost = true;
            Native.Flash(Handle);
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            Activate();
            Native.SetForegroundWindow(Handle);
            Ring();
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            // ✕ / Alt+F4 don't close it — only logging the call (or the buttons) does
            if (!Done && (e.CloseReason == CloseReason.UserClosing || e.CloseReason == CloseReason.TaskManagerClosing))
            {
                e.Cancel = true;
                return;
            }
            _tick.Stop();
            base.OnFormClosing(e);
        }

        protected override CreateParams CreateParams
        {
            get
            {
                var cp = base.CreateParams;
                cp.ClassStyle |= 0x200; // CS_NOCLOSE: no close in the window menu
                return cp;
            }
        }
    }
}
