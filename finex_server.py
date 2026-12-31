import json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PORT, DIR = 8791, Path(__file__).resolve().parent
print("Memuat MetaTrader5...", flush=True)
import MetaTrader5 as mt5

LOCK, STATE = threading.RLock(), {"mt5": False, "offset": None, "live": False}
TF = {"1":"M1","3":"M3","5":"M5","15":"M15","30":"M30","60":"H1","120":"H2","240":"H4","1D":"D1"}
CCY = "USD|EUR|GBP|JPY|AUD|NZD|CAD|CHF"
SAVE = DIR / "offset.txt"
try: STATE["offset"] = int(SAVE.read_text())
except Exception: pass

def symbols():
    return [s.name for s in (mt5.symbols_get() or [])
            if s.trade_calc_mode in (0, 5) or re.match(rf"(XAU|XAG|({CCY})({CCY}))", s.name)]

def resolve(name):
    """EURUSD -> nama asli broker, misalnya EURUSD.m"""
    if mt5.symbol_info(name): return name
    m = sorted((n for n in symbols() if n.startswith(name)), key=len)
    return m[0] if m else None

PATH, AKUN = [a for a in sys.argv[1:] if a != "--login"][:1], {}

def tanya():
    """Data akun hanya disimpan di memori selama server hidup."""
    from getpass import getpass
    AKUN["login"] = int(input("Nomor akun MT5: ").strip())
    AKUN["server"] = input("Nama server (persis seperti di MT5): ").strip()
    AKUN["password"] = getpass("Password (tidak terlihat saat diketik, lalu Enter): ")
    p = input("Lokasi terminal64.exe MT5 Finex (Enter = lewati): ").strip().strip('"')
    if p: PATH[:] = [p]

def connect():
    while True:
        if STATE["mt5"]:
            with LOCK: STATE["mt5"] = bool(mt5.terminal_info())
        if not STATE["mt5"]:
            print("Menghubungkan ke MT5 (bisa 1 menit)...", flush=True)
            STATE["mt5"] = mt5.initialize(*PATH, timeout=60000, **AKUN)
            print("MT5 tersambung" if STATE["mt5"] else f"Gagal: {mt5.last_error()}. Buka MT5 Finex dan login.", flush=True)
        time.sleep(30)

def clock():
    """Jam server broker dihitung dari tick yang benar-benar bergerak."""
    last, watch = {}, []
    while True:
        time.sleep(2)
        if not STATE["mt5"]: continue
        with LOCK:
            if not watch:
                watch = [n for n in map(resolve, ("EURUSD","USDJPY","GBPUSD","XAUUSD")) if n]
                for n in watch: mt5.symbol_select(n, True)
            for n in watch:
                k = mt5.symbol_info_tick(n)
                if not k: continue
                if n in last and k.time_msc != last[n]:
                    now = time.time(); off = round((k.time - now) / 1800) * 1800
                    if abs(k.time - off - now) < 90 and -43200 <= off <= 50400:
                        if not STATE["live"]: print(f"Jam server terbaca: UTC{off/3600:+g}", flush=True)
                        STATE.update(offset=off, live=True); SAVE.write_text(str(off))
                last[n] = k.time_msc

def info(name):
    mt5.symbol_select(name, True)
    s = mt5.symbol_info(name)
    if not s or not s.bid or not s.ask: return None
    return {"buy": s.bid, "sell": s.ask, "digits": s.digits,
            "pip": s.point * (10 if s.digits in (3, 5) else 1),
            "vpp": s.trade_tick_value / s.trade_tick_size if s.trade_tick_size else 0,
            "lotmin": s.volume_min, "lotstep": s.volume_step}

def health():
    t = mt5.terminal_info() if STATE["mt5"] else None
    a = mt5.account_info() if t else None
    msg = ("MT5 belum terbuka atau belum login" if not (t and a and t.connected)
           else "jam server belum terbaca (pasar tutup)" if STATE["offset"] is None else "siap")
    return {"ok": msg == "siap", "pesan": msg, "server": a.server if a else None,
            "mata_uang": a.currency if a else "USD", "jam_server": STATE["offset"], "jam_langsung": STATE["live"]}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.headers.get("Host") not in (f"localhost:{PORT}", f"127.0.0.1:{PORT}"):
            return self.send(403, {"error": "hanya localhost"})
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self.send(200, (DIR / "index.html").read_bytes(), "text/html")
            if not STATE["mt5"]:
                pesan = "MT5 belum terbuka atau belum login"
                if u.path == "/health": return self.send(200, {"ok": False, "pesan": pesan})
                return self.send(503, {"error": pesan})
            with LOCK:
                h = health()
                if u.path == "/health": return self.send(200, h)
                if not h["ok"]: return self.send(503, {"error": h["pesan"]})
                if u.path == "/api/summaries":
                    want = resolve(q["symbol"]) if "symbol" in q else None
                    names = [want] if want else symbols()
                    t = {n: i for n in names if (i := info(n))}
                    return self.send(200, {"tickers": t, "mata_uang": h["mata_uang"]})
                if u.path == "/tradingview/history_v2":
                    n, tf = resolve(q["symbol"]), TF[q["tf"]]
                    if not n: return self.send(404, {"error": "simbol tidak ada di MT5"})
                    mt5.symbol_select(n, True)
                    r = mt5.copy_rates_from_pos(n, getattr(mt5, "TIMEFRAME_" + tf), 0, min(int(q.get("count", 600)), 5000))
                    if r is None: return self.send(503, {"error": f"riwayat belum siap {mt5.last_error()}"})
                    o = STATE["offset"]
                    return self.send(200, [{"Time": int(x["time"]) - o, "Open": float(x["open"]), "High": float(x["high"]),
                        "Low": float(x["low"]), "Close": float(x["close"]), "Volume": int(x["tick_volume"])} for x in r])
            self.send(404, {"error": "tidak ada"})
        except Exception as e:
            self.send(500, {"error": str(e)})

if "--login" in sys.argv: tanya()
try: srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
except OSError: sys.exit(f"Port {PORT} sudah dipakai. Tutup CMD server yang lama.")
print(f"Buka http://localhost:{PORT}  (cek: /health). Jangan tutup CMD ini.", flush=True)
threading.Thread(target=connect, daemon=True).start()
threading.Thread(target=clock, daemon=True).start()
srv.serve_forever()
