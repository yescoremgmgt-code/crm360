// v2.103: talking to the CRM. The app links itself once the person is logged in inside the app window
// (POST /api/me/desktop-devices with the window's own login cookies), then reads alerts with that PC code.
using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;

namespace Crm360
{
    internal sealed class ApiResult
    {
        public int Status;
        public string Body;
        public bool Ok { get { return Status >= 200 && Status < 300; } }
        public Dictionary<string, object> Json { get { try { return Crm360.Json.Parse(Body); } catch { return null; } } }

        public string ErrorMessage
        {
            get
            {
                try
                {
                    var j = Json;
                    if (j != null)
                    {
                        object d;
                        if (j.TryGetValue("detail", out d))
                        {
                            var dd = d as Dictionary<string, object>;
                            if (dd != null && dd.ContainsKey("message")) return Convert.ToString(dd["message"]);
                            if (d is string) return (string)d;
                        }
                        if (j.ContainsKey("message")) return Convert.ToString(j["message"]);
                    }
                }
                catch { }
                return Status == 0 ? "No connection to the CRM." : "The CRM answered " + Status + ".";
            }
        }
    }

    internal static class Api
    {
        private static readonly HttpClient Http;

        static Api()
        {
            ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; // TLS 1.2
            var handler = new HttpClientHandler { UseCookies = false, AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate };
            Http = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(25) };
            Http.DefaultRequestHeaders.UserAgent.ParseAdd("CRM360App/" + Config.VersionText + " (Windows)");
        }

        public static async Task<ApiResult> Send(HttpMethod method, string path, object body = null,
                                                 Dictionary<string, string> headers = null)
        {
            var r = new ApiResult();
            try
            {
                using (var req = new HttpRequestMessage(method, Config.Server + path))
                {
                    if (headers != null)
                        foreach (var h in headers) req.Headers.TryAddWithoutValidation(h.Key, h.Value);
                    if (body != null)
                        req.Content = new StringContent(Crm360.Json.Write(body), Encoding.UTF8, "application/json");
                    using (var resp = await Http.SendAsync(req).ConfigureAwait(true))
                    {
                        r.Status = (int)resp.StatusCode;
                        r.Body = await resp.Content.ReadAsStringAsync().ConfigureAwait(true);
                    }
                }
            }
            catch (Exception ex)
            {
                r.Status = 0;
                r.Body = "";
                Log.Write("HTTP " + method + " " + path + ": " + ex.GetType().Name + " " + ex.Message);
            }
            return r;
        }

        public static Task<ApiResult> WithToken(HttpMethod method, string path, string token, object body = null)
        {
            return Send(method, path, body, new Dictionary<string, string> { { "X-Desktop-Token", token } });
        }

        public static async Task<byte[]> Download(string path)
        {
            try { return await Http.GetByteArrayAsync(Config.Server + path).ConfigureAwait(true); }
            catch (Exception ex) { Log.Write("Download " + path + ": " + ex.Message); return null; }
        }
    }
}
