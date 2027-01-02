// Netwerkscan en doorgang naar apparaten in het netwerk van de klant (v2.174). Gaat over het versleutelde kanaal mee met de actie (h_hulpmiddelen,
// h_netweb) en wordt daar door Windows PowerShell vertaald: niets wordt geinstalleerd of bewaard. Alleen ASCII en C# 5 (Windows PowerShell 5.1).
// JdNet: open poorten en wat een apparaat zelf over zijn naam en model vertelt, zonder aan te melden. JdMux: meerdere verbindingen over een tunnel.
using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

public static class JdNet
{
    static readonly SemaphoreSlim Poort = new SemaphoreSlim(300), Web = new SemaphoreSlim(40);
    class R { public string Ip; public List<int> P = new List<int>(); public Dictionary<string, string> I = new Dictionary<string, string>(); }
    class W { public string Kop = ""; public string Tekst = ""; public string Cert = ""; public bool Ok; }
    static Dictionary<string, R> Alle;

    static void Zet(string ip, string k, string w)
    {
        if (w == null) return;
        w = Regex.Replace(Regex.Replace(w, "[\\x00-\\x1f\\x7f]+", " "), "\\s+", " ").Trim();
        if (w.Length == 0 || w.Length > 400) return;
        R r; if (!Alle.TryGetValue(ip, out r)) return;
        lock (r) { if (!r.I.ContainsKey(k)) r.I[k] = w.Length > 160 ? w.Substring(0, 160) : w; }
    }
    static void Stil(Task t) { t.ContinueWith(x => { var e = x.Exception; }, TaskContinuationOptions.OnlyOnFaulted); }
    static async Task<bool> Binnen(Task t, int ms)
    {
        if (await Task.WhenAny(t, Task.Delay(ms)).ConfigureAwait(false) != t) { Stil(t); return false; }
        try { await t.ConfigureAwait(false); return true; } catch { return false; }
    }
    static async Task<TcpClient> Open(string ip, int p, int ms)
    {
        var c = new TcpClient(); c.NoDelay = true; Task t = null;
        try { t = c.ConnectAsync(ip, p); } catch { c.Close(); return null; }
        if (await Binnen(t, ms).ConfigureAwait(false) && c.Connected) return c;
        try { c.Close(); } catch { }
        return null;
    }
    static async Task Poorten(R r, int p)
    {
        await Poort.WaitAsync().ConfigureAwait(false);
        try { var c = await Open(r.Ip, p, 1200).ConfigureAwait(false); if (c != null) { lock (r) r.P.Add(p); c.Close(); } } finally { Poort.Release(); }
    }

    // ---------------------------------------------------------------- webpagina: titel, model en certificaat
    static async Task<W> Haal(string ip, int poort, bool tls, string pad)
    {
        var w = new W(); var c = await Open(ip, poort, 2500).ConfigureAwait(false); if (c == null) return w;
        try
        {
            Stream s = c.GetStream();
            if (tls)
            {
                var z = new SslStream(s, false, (a, cert, k, f) => { try { w.Cert = new X509Certificate2(cert).GetNameInfo(X509NameType.SimpleName, false); } catch { } return true; });
                if (!await Binnen(z.AuthenticateAsClientAsync(ip, null, SslProtocols.Tls | SslProtocols.Tls11 | SslProtocols.Tls12, false), 4000).ConfigureAwait(false)) return w;
                s = z;
            }
            var v = Encoding.ASCII.GetBytes("GET " + pad + " HTTP/1.1\r\nHost: " + ip + (poort == 80 || poort == 443 ? "" : ":" + poort) + "\r\nUser-Agent: Mozilla/5.0\r\nAccept: text/html,*/*\r\nConnection: close\r\n\r\n");
            if (!await Binnen(s.WriteAsync(v, 0, v.Length), 2000).ConfigureAwait(false)) return w;
            var m = new MemoryStream(); var b = new byte[16384]; var tot = DateTime.UtcNow.AddSeconds(4);
            while (m.Length < 98304 && DateTime.UtcNow < tot)
            {
                var t = s.ReadAsync(b, 0, b.Length); if (!await Binnen(t, 2500).ConfigureAwait(false) || t.Result <= 0) break;
                m.Write(b, 0, t.Result); if (m.Length > 200 && Encoding.ASCII.GetString(m.GetBuffer(), 0, (int)m.Length).IndexOf("</title>", StringComparison.OrdinalIgnoreCase) > 0) break;
            }
            var ruw = m.ToArray(); string x; try { x = new UTF8Encoding(false, true).GetString(ruw); } catch { x = Encoding.GetEncoding(28591).GetString(ruw); }
            var i = x.IndexOf("\r\n\r\n", StringComparison.Ordinal); w.Kop = i < 0 ? x : x.Substring(0, i); w.Tekst = i < 0 ? "" : x.Substring(i + 4); w.Ok = x.StartsWith("HTTP/", StringComparison.OrdinalIgnoreCase);
        }
        catch { }
        finally { try { c.Close(); } catch { } }
        return w;
    }
    static string Vind(string t, string patroon) { var m = Regex.Match(t, patroon, RegexOptions.IgnoreCase | RegexOptions.Singleline, TimeSpan.FromSeconds(1)); return m.Success ? m.Groups[1].Value : ""; }
    static async Task WebInfo(R r, int poort, bool tls)
    {
        await Web.WaitAsync().ConfigureAwait(false);
        try
        {
            var pad = "/";
            for (var n = 0; n < 4; n++)
            {
                var w = await Haal(r.Ip, poort, tls, pad).ConfigureAwait(false);
                if (w.Cert != "") Zet(r.Ip, "cert", w.Cert);
                if (!w.Ok) return;
                Zet(r.Ip, "realm", Vind(w.Kop, "WWW-Authenticate:[^\\r\\n]*?realm=\"([^\"]*)\""));
                Zet(r.Ip, "srv", Vind(w.Kop, "\\r\\nServer:\\s*([^\\r\\n]*)"));
                Zet(r.Ip, "titel", WebUtility.HtmlDecode(Vind(w.Tekst, "<title[^>]*>(.*?)</title>")));
                var naar = Vind(w.Kop, "\\r\\nLocation:\\s*([^\\r\\n]+)").Trim();
                if (naar == "") naar = Vind(w.Tekst, "http-equiv=[\"']?refresh[^>]*url=['\"]?([^'\">\\s]+)");
                if (naar == "" && w.Tekst.Length < 4000) naar = Vind(w.Tekst, "location(?:\\.href)?\\s*=\\s*[\"']([^\"']+)[\"']");
                if (naar == "") return;
                Uri u; if (!Uri.TryCreate(new Uri((tls ? "https://" : "http://") + r.Ip + ":" + poort + pad), naar, out u) || u.Host != r.Ip || !u.Scheme.StartsWith("http")) return;   // nooit naar een ander apparaat of internet
                var zelfde = u.Port == poort && (u.Scheme == "https") == tls && u.PathAndQuery == pad; if (zelfde) return;
                pad = u.PathAndQuery; poort = u.Port; tls = u.Scheme == "https";
            }
        }
        catch { }
        finally { Web.Release(); }
    }
    static async Task Ssh(R r)
    {
        var c = await Open(r.Ip, 22, 2000).ConfigureAwait(false); if (c == null) return;
        try { var b = new byte[255]; var t = c.GetStream().ReadAsync(b, 0, b.Length); if (await Binnen(t, 2000).ConfigureAwait(false) && t.Result > 4) { var x = Encoding.ASCII.GetString(b, 0, t.Result).Split('\n')[0]; if (x.StartsWith("SSH-")) Zet(r.Ip, "ssh", x.Trim()); } } catch { } finally { try { c.Close(); } catch { } }
    }

    // ---------------------------------------------------------------- Windows en NAS: de computer noemt zijn naam in het eerste antwoord, er wordt niet aangemeld
    static byte[] Smb(int opdracht, int nr, byte[] inhoud)
    {
        var m = new MemoryStream(); var b = new BinaryWriter(m);
        b.Write(new byte[] { 0, 0, 0, 0, 0xFE, 0x53, 0x4D, 0x42 }); b.Write((short)64); b.Write((short)0); b.Write(0); b.Write((short)opdracht); b.Write((short)31); b.Write(0); b.Write(0); b.Write((long)nr); b.Write(0); b.Write(0); b.Write(0L); b.Write(new byte[16]); b.Write(inhoud);
        var r = m.ToArray(); var n = r.Length - 4; r[1] = (byte)(n >> 16); r[2] = (byte)(n >> 8); r[3] = (byte)n; return r;
    }
    static async Task<byte[]> SmbLees(Stream s)
    {
        var k = new byte[4]; if (!await Vol(s, k, 4).ConfigureAwait(false)) return null; var n = (k[1] << 16) | (k[2] << 8) | k[3]; if (n < 64 || n > 65536) return null;
        var d = new byte[n]; return await Vol(s, d, n).ConfigureAwait(false) ? d : null;
    }
    static async Task<bool> Vol(Stream s, byte[] b, int n) { var i = 0; while (i < n) { var t = s.ReadAsync(b, i, n - i); if (!await Binnen(t, 2500).ConfigureAwait(false) || t.Result <= 0) return false; i += t.Result; } return true; }
    static async Task WinNaam(R r)
    {
        var c = await Open(r.Ip, 445, 2000).ConfigureAwait(false); if (c == null) return;
        try
        {
            var s = c.GetStream(); var m = new MemoryStream(); var b = new BinaryWriter(m);
            b.Write((short)36); b.Write((short)4); b.Write((short)1); b.Write((short)0); b.Write(0); b.Write(Guid.NewGuid().ToByteArray()); b.Write(0L); foreach (var d in new[] { 0x0202, 0x0210, 0x0300, 0x0302 }) b.Write((short)d);
            var x = Smb(0, 0, m.ToArray()); await s.WriteAsync(x, 0, x.Length).ConfigureAwait(false); if (await SmbLees(s).ConfigureAwait(false) == null) return;
            var nt = new byte[40]; Encoding.ASCII.GetBytes("NTLMSSP").CopyTo(nt, 0); nt[8] = 1; BitConverter.GetBytes(0xE2088297u).CopyTo(nt, 12); nt[32] = 10; nt[39] = 15;
            m = new MemoryStream(); b = new BinaryWriter(m); b.Write((short)25); b.Write((byte)0); b.Write((byte)1); b.Write(0); b.Write(0); b.Write((short)88); b.Write((short)nt.Length); b.Write(0L); b.Write(nt);
            x = Smb(1, 1, m.ToArray()); await s.WriteAsync(x, 0, x.Length).ConfigureAwait(false); var a = await SmbLees(s).ConfigureAwait(false); if (a == null) return;
            var z = Encoding.GetEncoding(28591).GetString(a).IndexOf("NTLMSSP\0\u0002\0\0\0", StringComparison.Ordinal); if (z < 0 || z + 56 > a.Length) return;
            int len = BitConverter.ToUInt16(a, z + 40), q = z + BitConverter.ToInt32(a, z + 44), eind = Math.Min(a.Length, q + len);
            while (q >= 0 && q + 4 <= eind) { int id = BitConverter.ToUInt16(a, q), n = BitConverter.ToUInt16(a, q + 2); q += 4; if (id == 0 || q + n > eind) break; var t = Encoding.Unicode.GetString(a, q, n); if (id == 1) Zet(r.Ip, "win", t); else if (id == 2) Zet(r.Ip, "windom", t); else if (id == 3) Zet(r.Ip, "windns", t); q += n; }
            if (a[z + 48] >= 6) Zet(r.Ip, "winver", a[z + 48] + "." + a[z + 49] + "." + BitConverter.ToUInt16(a, z + 50));
        }
        catch { }
        finally { try { c.Close(); } catch { } }
    }

    // ---------------------------------------------------------------- UDP: NetBIOS, SNMP, mDNS, LLMNR en UPnP. Alleen vragen en luisteren.
    static UdpClient Udp(IPAddress lokaal)
    {
        var u = new UdpClient(new IPEndPoint(lokaal, 0)); try { u.Client.IOControl(-1744830452, new byte[4], null); } catch { }   // geen fout bij 'poort onbereikbaar'
        u.Client.ReceiveBufferSize = 1 << 20; if (!lokaal.Equals(IPAddress.Any)) try { u.Client.SetSocketOption(SocketOptionLevel.IP, SocketOptionName.MulticastInterface, lokaal.GetAddressBytes()); } catch { }
        return u;
    }
    static void Stuur(UdpClient u, byte[] d, string ip, int poort) { try { u.Send(d, d.Length, ip, poort); } catch { } }
    static void Luister(UdpClient u, int ms, Action<byte[], string> doe)
    {
        var tot = DateTime.UtcNow.AddMilliseconds(ms);
        while (DateTime.UtcNow < tot) { try { if (u.Available == 0) { Thread.Sleep(10); continue; } var v = new IPEndPoint(IPAddress.Any, 0); var d = u.Receive(ref v); doe(d, v.Address.ToString()); } catch { } }
    }
    static byte[] DnsVraag(IEnumerable<string> namen, short nr)
    {
        var m = new MemoryStream(); var l = new List<string>(namen); m.Write(new byte[] { (byte)(nr >> 8), (byte)nr, 0, 0, (byte)(l.Count >> 8), (byte)l.Count, 0, 0, 0, 0, 0, 0 }, 0, 12);
        foreach (var n in l) { foreach (var d in n.Split('.')) { var b = Encoding.UTF8.GetBytes(d); m.WriteByte((byte)b.Length); m.Write(b, 0, b.Length); } m.Write(new byte[] { 0, 0, 12, 0, 1 }, 0, 5); }
        return m.ToArray();
    }
    static string DnsNaam(byte[] b, ref int p)
    {
        var s = new StringBuilder(); var q = p; var sprong = false; var n = 0;
        while (q < b.Length && n++ < 60) { int l = b[q]; if (l == 0) { q++; break; } if ((l & 0xC0) == 0xC0) { if (q + 1 >= b.Length) break; if (!sprong) p = q + 2; sprong = true; q = ((l & 0x3F) << 8) | b[q + 1]; continue; } if (q + 1 + l > b.Length) break; if (s.Length > 0) s.Append('.'); s.Append(Encoding.UTF8.GetString(b, q + 1, l)); q += 1 + l; }
        if (!sprong) p = q; return s.ToString();
    }
    static string Omgekeerd(string ip) { var d = ip.Split('.'); return d[3] + "." + d[2] + "." + d[1] + "." + d[0] + ".in-addr.arpa"; }
    static void DnsLees(byte[] b, string van, string soort)
    {
        if (b.Length < 12 || (b[2] & 0x80) == 0) return; int vragen = (b[4] << 8) | b[5], n = ((b[6] << 8) | b[7]) + ((b[8] << 8) | b[9]) + ((b[10] << 8) | b[11]), p = 12;
        for (var i = 0; i < vragen && p < b.Length; i++) { DnsNaam(b, ref p); p += 4; }
        for (var i = 0; i < n && p + 10 < b.Length; i++)
        {
            var naam = DnsNaam(b, ref p); if (p + 10 > b.Length) return; int t = (b[p] << 8) | b[p + 1], l = (b[p + 8] << 8) | b[p + 9]; p += 10; if (p + l > b.Length) return; var q = p; p += l;
            if (t == 12)
            {
                var w = DnsNaam(b, ref q); var m = Regex.Match(naam, "^(\\d+)\\.(\\d+)\\.(\\d+)\\.(\\d+)\\.in-addr\\.arpa$", RegexOptions.IgnoreCase);
                if (m.Success) Zet(m.Groups[4].Value + "." + m.Groups[3].Value + "." + m.Groups[2].Value + "." + m.Groups[1].Value, soort, w);
                else if (naam.StartsWith("_") && !naam.StartsWith("_services.") && w.Length > naam.Length + 1 && w.EndsWith(naam, StringComparison.OrdinalIgnoreCase)) { Zet(van, "dienst", w.Substring(0, w.Length - naam.Length - 1)); Zet(van, "dsoort", naam.Split('.')[0].TrimStart('_')); }
            }
            else if (t == 1 && l == 4) Zet(b[q] + "." + b[q + 1] + "." + b[q + 2] + "." + b[q + 3], soort, naam);
            else if (t == 16) { var e = q + l; while (q < e) { int k = b[q++]; if (k == 0 || q + k > e) break; var x = Encoding.UTF8.GetString(b, q, k); q += k; var g = x.IndexOf('='); if (g < 1) continue; var s = x.Substring(0, g).ToLowerInvariant(); var w = x.Substring(g + 1); if (s == "fn") Zet(van, "vriend", w); else if (s == "ty" || s == "md" || s == "model" || s == "am" || s == "usb_mdl") Zet(van, "model", w); } }
        }
    }
    static string Snmp(byte[] b, byte nr)
    {
        var oid = new byte[] { 0x06, 0x08, 0x2B, 6, 1, 2, 1, 1, nr, 0 };
        for (var i = 0; i + oid.Length + 2 < b.Length; i++)
        {
            var j = 0; while (j < oid.Length && b[i + j] == oid[j]) j++; if (j < oid.Length) continue; var p = i + j; if (b[p] != 4) return ""; int l = b[++p]; p++;
            if ((l & 0x80) != 0) { var k = l & 0x7F; l = 0; while (k-- > 0 && p < b.Length) l = (l << 8) | b[p++]; }
            return p + l <= b.Length && l >= 0 ? Encoding.UTF8.GetString(b, p, l) : "";
        }
        return "";
    }
    static void UdpNamen(string[] ips, string[] eigen)
    {
        var nb = new byte[] { 0x4A, 0x44, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0x20, 0x43, 0x4B, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0x41, 0, 0, 0x21, 0, 1 };
        var sn = new byte[] { 0x30, 0x37, 2, 1, 0, 4, 6, 0x70, 0x75, 0x62, 0x6C, 0x69, 0x63, 0xA0, 0x2A, 2, 4, 0x4A, 0x44, 0, 1, 2, 1, 0, 2, 1, 0, 0x30, 0x1C, 0x30, 0x0C, 6, 8, 0x2B, 6, 1, 2, 1, 1, 1, 0, 5, 0, 0x30, 0x0C, 6, 8, 0x2B, 6, 1, 2, 1, 1, 5, 0, 5, 0 };
        var ta = new List<Task>();
        ta.Add(Task.Factory.StartNew(() => { using (var u = Udp(IPAddress.Any)) { for (var n = 0; n < 2; n++) { foreach (var ip in ips) Stuur(u, nb, ip, 137); Luister(u, 1100, (b, van) => { if (b.Length > 57) for (var i = 0; i < b[56] && 57 + 18 * i + 17 < b.Length; i++) { var q = 57 + 18 * i; if (b[q + 15] == 0 && (b[q + 16] & 0x80) == 0) { Zet(van, "netbios", Encoding.ASCII.GetString(b, q, 15)); break; } } }); } } }, TaskCreationOptions.LongRunning));
        ta.Add(Task.Factory.StartNew(() => { using (var u = Udp(IPAddress.Any)) { for (var n = 0; n < 2; n++) { foreach (var ip in ips) Stuur(u, sn, ip, 161); Luister(u, 1300, (b, van) => { Zet(van, "snmp", Snmp(b, 5)); Zet(van, "descr", Snmp(b, 1)); }); } } }, TaskCreationOptions.LongRunning));
        var diensten = new List<string>(); foreach (var d in "_googlecast _airplay _raop _ipp _ipps _printer _pdl-datastream _http _hap _smb _workstation _companion-link _sonos _hue _axis-video _rfb _ssh _uscan _ewelink _shelly _esphomelib".Split(' ')) diensten.Add(d + "._tcp.local");
        foreach (var e in eigen)
        {
            var lok = IPAddress.Parse(e);
            ta.Add(Task.Factory.StartNew(() => { using (var u = Udp(lok)) { for (var n = 0; n < 2; n++) { Stuur(u, DnsVraag(diensten, 0), "224.0.0.251", 5353); foreach (var ip in ips) { var v = DnsVraag(new[] { Omgekeerd(ip) }, 0); Stuur(u, v, ip, 5353); Stuur(u, v, "224.0.0.251", 5353); } Luister(u, 1800, (b, van) => DnsLees(b, van, "mdns")); } } }, TaskCreationOptions.LongRunning));
            ta.Add(Task.Factory.StartNew(() => { using (var u = Udp(lok)) { foreach (var ip in ips) { var v = DnsVraag(new[] { Omgekeerd(ip) }, 0x4A44); Stuur(u, v, ip, 5355); Stuur(u, v, "224.0.0.252", 5355); } Luister(u, 1800, (b, van) => DnsLees(b, van, "llmnr")); } }, TaskCreationOptions.LongRunning));
            ta.Add(Task.Factory.StartNew(() => {
                var gezien = new ConcurrentDictionary<string, bool>(); var x = new List<Task>();
                using (var u = Udp(lok)) { foreach (var st in new[] { "upnp:rootdevice", "ssdp:all" }) Stuur(u, Encoding.ASCII.GetBytes("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\nST: " + st + "\r\n\r\n"), "239.255.255.250", 1900);
                    Luister(u, 2600, (b, van) => { Uri l; if (Alle.ContainsKey(van) && Uri.TryCreate(Vind(Encoding.ASCII.GetString(b), "LOCATION:\\s*(\\S+)"), UriKind.Absolute, out l) && l.Host == van && l.Scheme == "http" && gezien.Count < 400 && gezien.TryAdd(van + l, true)) x.Add(Upnp(van, l)); }); }
                try { Task.WaitAll(x.ToArray(), 5000); } catch { }
            }, TaskCreationOptions.LongRunning));
        }
        try { Task.WaitAll(ta.ToArray(), 12000); } catch { }
    }
    static async Task Upnp(string ip, Uri l)
    {
        var w = await Haal(ip, l.Port, false, l.PathAndQuery).ConfigureAwait(false); if (!w.Ok) return;
        Zet(ip, "upnp", WebUtility.HtmlDecode(Vind(w.Tekst, "<friendlyName>(.*?)</friendlyName>"))); var m = (Vind(w.Tekst, "<manufacturer>(.*?)</manufacturer>") + " " + Vind(w.Tekst, "<modelName>(.*?)</modelName>")).Trim(); Zet(ip, "upmodel", WebUtility.HtmlDecode(m));
    }

    static async Task Info(R r)
    {
        var l = new List<Task>(); Func<int, bool> h = p => r.P.Contains(p);
        if (h(80)) l.Add(WebInfo(r, 80, false)); else if (h(8080)) l.Add(WebInfo(r, 8080, false)); else if (h(5000)) l.Add(WebInfo(r, 5000, false)); else if (h(631)) l.Add(WebInfo(r, 631, false));
        if (h(443)) l.Add(WebInfo(r, 443, true)); else if (h(8443)) l.Add(WebInfo(r, 8443, true)); else if (h(5001)) l.Add(WebInfo(r, 5001, true));
        if (h(445)) l.Add(WinNaam(r)); if (h(22)) l.Add(Ssh(r));
        foreach (var t in l) try { await Binnen(t, 14000).ConfigureAwait(false); } catch { }
    }
    /// <summary>Per adres: de open poorten en wat het apparaat over zichzelf vertelt.</summary>
    public static Hashtable Kijk(string[] ips, int[] poorten, string[] eigen)
    {
        ServicePointManager.DefaultConnectionLimit = 200; int a, b; ThreadPool.GetMinThreads(out a, out b); if (a < 48) ThreadPool.SetMinThreads(48, Math.Max(b, 48));
        var alle = new Dictionary<string, R>(); foreach (var ip in ips) alle[ip] = new R { Ip = ip }; Alle = alle;
        var udp = Task.Factory.StartNew(() => UdpNamen(ips, eigen), TaskCreationOptions.LongRunning);
        var l = new List<Task>(); foreach (var r in alle.Values) foreach (var p in poorten) l.Add(Poorten(r, p));
        try { Task.WaitAll(l.ToArray(), 90000); } catch { }
        l.Clear(); foreach (var r in alle.Values) if (r.P.Count > 0) l.Add(Info(r));
        try { Task.WaitAll(l.ToArray(), 45000); } catch { }
        try { udp.Wait(15000); } catch { }
        var uit = new Hashtable();
        foreach (var r in alle.Values) lock (r) { var i = new Hashtable(); foreach (var k in r.I) i[k.Key] = k.Value; var p = r.P.ToArray(); Array.Sort(p); uit[r.Ip] = new Hashtable { { "p", p }, { "i", i } }; }
        return uit;
    }
}

/// <summary>Meerdere TCP-verbindingen naar apparaten in het eigen netwerk over een enkele tunnel. Stuk = soort (1), nummer (4), lengte (4), inhoud.
/// Soort: 1 openen ("adres:poort"), 2 gegevens, 3 dicht (inhoud = reden), 4 verwerkt (aantal bytes), 5 open.</summary>
public class JdMux
{
    const int RUIM = 1 << 20;
    class K { public int Id; public TcpClient C; public long Vrij = RUIM; public bool Dicht; public SemaphoreSlim Ruimte = new SemaphoreSlim(0); public ConcurrentQueue<byte[]> In = new ConcurrentQueue<byte[]>(); public SemaphoreSlim Nieuw = new SemaphoreSlim(0); }
    readonly ConcurrentDictionary<int, K> _k = new ConcurrentDictionary<int, K>(); readonly Queue<byte[]> _uit = new Queue<byte[]>(); readonly object _slot = new object(); readonly bool _proef;
    TaskCompletionSource<int> _wacht; byte[] _wb; int _wo, _wn, _kop; bool _weg; byte[] _rest = new byte[0];
    public JdMux(bool proef) { _proef = proef; }
    static int Getal(byte[] b, int i) { return (b[i] << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3]; }
    static void Schrijf(byte[] b, int i, int w) { b[i] = (byte)(w >> 24); b[i + 1] = (byte)(w >> 16); b[i + 2] = (byte)(w >> 8); b[i + 3] = (byte)w; }
    void Stuur(byte soort, int id, byte[] d, int n)
    {
        var x = new byte[9 + n]; x[0] = soort; Schrijf(x, 1, id); Schrijf(x, 5, n); if (n > 0) Buffer.BlockCopy(d, 0, x, 9, n); TaskCompletionSource<int> w = null; var g = 0;
        lock (_slot) { if (_weg) return; _uit.Enqueue(x); if (_wacht != null) { w = _wacht; _wacht = null; g = Vul(_wb, _wo, _wn); } }
        if (w != null) w.SetResult(g);
    }
    int Vul(byte[] b, int o, int n) { var i = 0; while (i < n && _uit.Count > 0) { var x = _uit.Peek(); var m = Math.Min(n - i, x.Length - _kop); Buffer.BlockCopy(x, _kop, b, o + i, m); i += m; _kop += m; if (_kop == x.Length) { _uit.Dequeue(); _kop = 0; } } return i; }
    public Task<int> ReadAsync(byte[] b, int o, int n) { lock (_slot) { if (_uit.Count > 0) return Task.FromResult(Vul(b, o, n)); if (_weg) return Task.FromResult(0); _wacht = new TaskCompletionSource<int>(TaskCreationOptions.None); _wb = b; _wo = o; _wn = n; return _wacht.Task; } }
    public Task WriteAsync(byte[] p, int o, int n)
    {
        var b = new byte[_rest.Length + n]; Buffer.BlockCopy(_rest, 0, b, 0, _rest.Length); Buffer.BlockCopy(p, o, b, _rest.Length, n); var i = 0;
        while (b.Length - i >= 9) { var l = Getal(b, i + 5); if (l < 0 || l > RUIM) { Close(); break; } if (b.Length - i - 9 < l) break; var d = new byte[l]; Buffer.BlockCopy(b, i + 9, d, 0, l); Verwerk(b[i], Getal(b, i + 1), d); i += 9 + l; }
        _rest = new byte[b.Length - i]; Buffer.BlockCopy(b, i, _rest, 0, _rest.Length); return Task.FromResult(0);
    }
    void Verwerk(byte soort, int id, byte[] d)
    {
        K k;
        if (soort == 1) { if (_k.Count >= 64) { Fout(id, "Er staan te veel verbindingen open."); return; } k = new K { Id = id }; if (_k.TryAdd(id, k)) { var t = Lus(k, Encoding.ASCII.GetString(d)); } return; }
        if (!_k.TryGetValue(id, out k)) return;
        if (soort == 2) { k.In.Enqueue(d); k.Nieuw.Release(); } else if (soort == 3) { k.Dicht = true; k.Nieuw.Release(); k.Ruimte.Release(); } else if (soort == 4 && d.Length == 4) { Interlocked.Add(ref k.Vrij, Getal(d, 0)); k.Ruimte.Release(); }
    }
    void Fout(int id, string t) { var b = Encoding.UTF8.GetBytes(t); Stuur(3, id, b, b.Length); }
    bool Mag(IPAddress a) { var b = a.GetAddressBytes(); return b.Length == 4 && (b[0] == 10 || (b[0] == 172 && b[1] >= 16 && b[1] < 32) || (b[0] == 192 && b[1] == 168) || (_proef && b[0] == 127)); }
    async Task Lus(K k, string doel)
    {
        var reden = "";
        try
        {
            var d = doel.Split(':'); IPAddress a; int p; if (d.Length != 2 || !IPAddress.TryParse(d[0], out a) || !Mag(a) || !int.TryParse(d[1], out p) || p < 1 || p > 65535) { reden = "Dit adres hoort niet bij het netwerk van de klant."; return; }
            k.C = new TcpClient(); k.C.NoDelay = true; var v = k.C.ConnectAsync(a, p);
            if (await Task.WhenAny(v, Task.Delay(8000)).ConfigureAwait(false) != v) { var stil = v.ContinueWith(x => { var e = x.Exception; }); reden = "Het apparaat reageert niet."; return; }
            await v.ConfigureAwait(false); Stuur(5, k.Id, null, 0); var s = k.C.GetStream(); var sch = Schrijver(k, s); var b = new byte[32768];
            while (!k.Dicht)
            {
                while (Interlocked.Read(ref k.Vrij) <= 0 && !k.Dicht) await k.Ruimte.WaitAsync().ConfigureAwait(false);
                var n = await s.ReadAsync(b, 0, b.Length).ConfigureAwait(false); if (n <= 0) break; Interlocked.Add(ref k.Vrij, -n); Stuur(2, k.Id, b, n);
            }
        }
        catch (Exception e) { if (!k.Dicht) { while (e.InnerException != null) e = e.InnerException; reden = e is SocketException ? "Het apparaat neemt geen verbinding aan." : e.Message; } }
        finally { K x; k.Dicht = true; k.Nieuw.Release(); _k.TryRemove(k.Id, out x); Fout(k.Id, reden); try { if (k.C != null) k.C.Close(); } catch { } }
    }
    async Task Schrijver(K k, NetworkStream s)
    {
        try
        {
            while (true) { await k.Nieuw.WaitAsync().ConfigureAwait(false); byte[] d; if (k.In.TryDequeue(out d)) { await s.WriteAsync(d, 0, d.Length).ConfigureAwait(false); var n = new byte[4]; Schrijf(n, 0, d.Length); Stuur(4, k.Id, n, 4); } else if (k.Dicht) break; }
        }
        catch { }
        k.Dicht = true; k.Ruimte.Release(); try { k.C.Close(); } catch { }
    }
    public void Close()
    {
        TaskCompletionSource<int> w; lock (_slot) { _weg = true; _uit.Clear(); w = _wacht; _wacht = null; } if (w != null) w.SetResult(0);
        foreach (var k in _k.Values) { k.Dicht = true; k.Nieuw.Release(); k.Ruimte.Release(); try { if (k.C != null) k.C.Close(); } catch { } }
    }
}
