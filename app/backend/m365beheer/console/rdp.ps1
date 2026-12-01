# Justdata extern bureaublad (Windows): venster in huisstijl rond het RDP-onderdeel van Windows. Eigen proces: de app (en Windows Verkenner)
# wachten er nooit op. Verbindt alleen met de lokale tunnel van de app. Windows vraagt zelf om de inloggegevens; de app ziet ze niet.
param([int]$poort, [string]$naam, [string]$gebruiker, [string]$klembord = '1', [string]$vol = '0', [string]$ikoon = '', [string]$aanmelden = '0')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -ReferencedAssemblies System.Windows.Forms, System.Drawing, Microsoft.CSharp, System.Core -TypeDefinition @'
using System; using System.Drawing; using System.Runtime.InteropServices; using System.Windows.Forms;
public class RdpAx : AxHost { public RdpAx() : base("a0c63c30-f08d-4ab4-907c-34905d770c7d") { } public object O { get { return GetOcx(); } } }
public class RdpVenster : Form {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] static extern int SetCurrentProcessExplicitAppUserModelID(string id);
    public static void Dpi() { SetCurrentProcessExplicitAppUserModelID("Justdata.ExternBureaublad"); SetProcessDPIAware(); }
    RdpAx ax = new RdpAx(); Panel kop = new Panel(), vak = new Panel(); Label stand = new Label(), naamL = new Label(); Timer t = new Timer(), maat = new Timer();
    int poort; string gebruiker; bool klem, was, vol, beginVol; FormWindowState vs; FormBorderStyle vb; int b0, h0;
    Button Knop(string x, int w, EventHandler h) { var k = new Button { Text = x, Width = w, Height = 32, Dock = DockStyle.Right, FlatStyle = FlatStyle.Flat, ForeColor = Color.White, BackColor = Color.FromArgb(0, 63, 107), Font = new Font("Segoe UI", 9f, FontStyle.Bold), TabStop = false }; k.FlatAppearance.BorderSize = 0; k.UseMnemonic = false; k.Width = Math.Max(w, TextRenderer.MeasureText(x, k.Font).Width + 30); k.Click += h; return k; }   // breedte volgt de tekst: ook bij 125% of 200% schaling nooit afgekapt
    public RdpVenster(int p, string n, string g, bool kl, bool v) {
        poort = p; gebruiker = g; klem = kl; beginVol = v; Text = n + " - Justdata extern bureaublad"; BackColor = Color.FromArgb(11, 31, 46); StartPosition = FormStartPosition.CenterScreen; KeyPreview = true;
        var s = Screen.PrimaryScreen.WorkingArea; ClientSize = new Size(Math.Min(1600, s.Width * 85 / 100), Math.Min(950, s.Height * 85 / 100)); MinimumSize = new Size(700, 480);
        kop.Dock = DockStyle.Top; kop.Height = hoogte = Math.Max(44, TextRenderer.MeasureText("Ag", naamL.Font = new Font("Segoe UI", 13f, FontStyle.Bold)).Height + 18); kop.BackColor = Color.FromArgb(27, 126, 169); kop.Padding = new Padding(14, 6, 8, 6);
        naamL.Text = n; naamL.AutoSize = true; naamL.Dock = DockStyle.Left; naamL.ForeColor = Color.White; naamL.Font = new Font("Segoe UI", 13f, FontStyle.Bold); naamL.Padding = new Padding(0, 2, 14, 0);
        stand.AutoSize = true; stand.Dock = DockStyle.Left; stand.ForeColor = Color.FromArgb(214, 240, 252); stand.Font = new Font("Segoe UI", 9.5f); stand.Padding = new Padding(0, 8, 0, 0); stand.Text = "verbinden...";
        kop.Controls.Add(stand); kop.Controls.Add(naamL);
        kop.Controls.Add(Knop("Ctrl+Alt+Del", 110, (a, e) => { try { ax.Focus(); SendKeys.Send("^%{END}"); } catch { } })); kop.Controls.Add(Knop("Opnieuw", 90, (a, e) => Verbind())); kop.Controls.Add(Knop("Volledig scherm", 130, (a, e) => Vol(!vol))); kop.Controls.Add(Knop("Minimaliseren", 115, (a, e) => WindowState = FormWindowState.Minimized)); kop.Controls.Add(Knop("Sluiten", 90, (a, e) => Close()));
        vak.Dock = DockStyle.Fill; ((System.ComponentModel.ISupportInitialize)ax).BeginInit(); ax.Dock = DockStyle.Fill; vak.Controls.Add(ax); Controls.Add(vak); Controls.Add(kop); ((System.ComponentModel.ISupportInitialize)ax).EndInit();
        Shown += (a, e) => { if (beginVol) Vol(true); Verbind(); }; t.Interval = 500; t.Tick += (a, e) => Tik(); t.Start(); maat.Interval = 700; maat.Tick += (a, e) => { maat.Stop(); Maat(); };
        vak.Resize += (a, e) => { maat.Stop(); maat.Start(); }; FormClosing += (a, e) => { t.Stop(); try { dynamic o = ax.O; if ((int)o.Connected != 0) o.Disconnect(); } catch { } };
    }
    int hoogte = 44; string geheim;
    public void Aanmelden(string g) { geheim = g; }
    void Vol(bool aan) { if (aan == vol) return; vol = aan; if (aan) { vs = WindowState; vb = FormBorderStyle; WindowState = FormWindowState.Normal; FormBorderStyle = FormBorderStyle.None; WindowState = FormWindowState.Maximized; } else { FormBorderStyle = vb; WindowState = vs; } kop.Height = aan ? hoogte - 8 : hoogte; }
    void Verbind() { try { dynamic o = ax.O; if ((int)o.Connected != 0) { opnieuw = true; o.Disconnect(); return; }
            o.Server = "127.0.0.1"; o.DesktopWidth = b0 = Math.Max(640, vak.Width & ~3); o.DesktopHeight = h0 = Math.Max(400, vak.Height & ~1); o.ColorDepth = 16; if (gebruiker != "") o.UserName = gebruiker;
            dynamic a = o.AdvancedSettings9; a.RDPPort = poort; a.EnableCredSspSupport = true; a.AuthenticationLevel = 0; a.SmartSizing = true; a.RedirectClipboard = klem; a.RedirectDrives = false; a.RedirectPrinters = false; a.RedirectSmartCards = false; a.RedirectPorts = false;
            a.EnableAutoReconnect = true; a.BitmapPersistence = 1; a.Compress = 1; a.NetworkConnectionType = 2; a.PerformanceFlags = 0x1 | 0x2 | 0x4 | 0x8 | 0x80; a.keepAliveInterval = 20000; o.SecuredSettings3.KeyboardHookMode = 1; try { a.AudioRedirectionMode = 2; } catch { }
            stand.Text = "verbinden..."; was = false; if (geheim != null) { a.ClearTextPassword = geheim; geheim = null; } o.Connect(); } catch (Exception e) { stand.Text = "Niet gelukt: " + e.Message; } }
    DateTime sinds; bool opnieuw;
    // Waarom is de verbinding weg? Leeg = gewoon klaar (afgemeld, verbinding verbroken in de sessie of netjes gesloten): het venster sluit dan vanzelf.
    public static string Reden(int r) {
        switch (r) {
            case 0: case 1: case 2: case 11: case 12: return "";
            case 3: return "De sessie is gesloten omdat hij te lang niet gebruikt is."; case 4: return "De maximale sessieduur is bereikt."; case 5: return "Iemand anders heeft de sessie overgenomen.";
            case 6: return "De server heeft te weinig geheugen."; case 7: case 8: return "De server weigert de verbinding."; case 9: return "Deze gebruiker heeft geen rechten voor extern bureaublad."; case 10: return "De server vraagt opnieuw om inloggegevens.";
            default: return r >= 256 && r <= 267 ? "Geen RDP-licentie beschikbaar op de server (code " + r + ")." : "De verbinding is verbroken (code " + r + ")."; } }
    public static bool Klaar(int r, double sec) { return r == 2 || r == 11 || r == 12 || ((r == 0 || r == 1) && sec >= 3); }
    void Tik() { try { dynamic o = ax.O; int c = (int)o.Connected;
            if (c == 1) { if (!was) { was = true; sinds = DateTime.UtcNow; } stand.Text = "verbonden - versleuteld via Justdata beheer"; return; }
            if (c == 2) { stand.Text = was ? "verbinding herstellen..." : "verbinden..."; return; }
            if (opnieuw) { opnieuw = false; Verbind(); return; }
            if (was) { was = false; int r = (int)o.ExtendedDisconnectReason; if (Klaar(r, (DateTime.UtcNow - sinds).TotalSeconds)) { t.Stop(); Close(); return; } stand.Text = (Reden(r) + " Klik op Opnieuw.").Trim(); }
            else if (stand.Text == "verbinden...") { int r = (int)o.ExtendedDisconnectReason; stand.Text = ((r > 2 && r != 11 && r != 12 ? Reden(r) : "Niet verbonden.") + " Klik op Opnieuw.").Trim(); }
        } catch { } }
    void Maat() { try { dynamic o = ax.O; int b = Math.Max(640, vak.Width & ~3), h = Math.Max(400, vak.Height & ~1); if ((int)o.Connected == 1 && WindowState != FormWindowState.Minimized && (b != b0 || h != h0)) { b0 = b; h0 = h; o.UpdateSessionDisplaySettings((uint)b, (uint)h, (uint)b, (uint)h, (uint)0, (uint)100, (uint)100); } } catch { } }
}
'@
[RdpVenster]::Dpi()
[System.Windows.Forms.Application]::EnableVisualStyles()
$v = New-Object RdpVenster ($poort, $naam, $gebruiker, ($klembord -eq '1'), ($vol -eq '1'))
if ($ikoon -and (Test-Path -LiteralPath $ikoon)) { $v.Icon = New-Object System.Drawing.Icon $ikoon }
if ($aanmelden -eq '1') { $v.Aanmelden([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadLine()))) }
[System.Windows.Forms.Application]::Run($v)
