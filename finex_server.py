"""Penghubung Band Radar ke terminal MT5 Finex (hanya membaca harga, tidak mengirim order).
Pasang: pip install MetaTrader5   Jalankan: python finex_server.py"""
import json, os, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import MetaTrader5 as mt5

PORT = int(os.environ.get("PORT", 8791))
DIR = os.path.dirname(os.path.abspath(__file__))
OFFSET_FILE = os.path.join(DIR, ".finex_offset")
TF = {60: "M1", 120: "M2", 180: "M3", 300: "M5", 900: "M15", 1800: "M30", 3600: "H1", 14400: "H4", 86400: "D1"}
LOCK = threading.Lock()

def symbol(pair):
    """Nama simbol di broker bisa berakhiran, misalnya EURUSD.x"""
    if not (len(pair) == 6 and pair.isalpha()):
        raise ValueError("pasangan tidak valid")
    if not mt5.terminal_info() and not mt5.initialize():
        raise ValueError("MT5 belum terbuka atau belum login")
    names = [s.name for s in (mt5.symbols_get(pair + "*") or [])]
    if not names:
        raise ValueError(pair + " tidak ada di akun ini")
    name = pair if pair in names else min(names, key=len)
    mt5.symbol_select(name, True)
    return name

def offset(name):
    """Selisih jam server broker terhadap UTC, dalam detik."""
    if "FINEX_OFFSET" in os.environ:
        return int(float(os.environ["FINEX_OFFSET"]) * 3600)
    t = mt5.symbol_info_tick(name)
    if t:
        diff = t.time - time.time()
        off = round(diff / 1800) * 1800
        if abs(diff - off) < 120 and abs(off) <= 14 * 3600:  # hanya saat tick masih baru
            with open(OFFSET_FILE, "w") as f:
                f.write(str(off))
            return off
    try:
        with open(OFFSET_FILE) as f:
            return int(f.read())
    except (OSError, ValueError):
        raise ValueError("jam server belum terbaca (pasar tutup). Coba saat pasar buka")

def candles(q):
    name, tf = symbol(q["symbol"]), int(q["tf"])
    if tf not in TF:
        raise ValueError("timeframe tidak didukung")
    frame, off = getattr(mt5, "TIMEFRAME_" + TF[tf]), offset(name)
    count = max(1, min(int(q.get("count", 600)), 5000))
    if q.get("end", "latest") == "latest":
        r = mt5.copy_rates_from_pos(name, frame, 0, count)
    else:
        r = mt5.copy_rates_from(name, frame, int(q["end"]) + off, count)
    if r is None:
        raise ValueError("MT5 tidak memberi data: " + str(mt5.last_error()))
    return [{"epoch": int(k["time"]) - off, "open": float(k["open"]), "high": float(k["high"]),
             "low": float(k["low"]), "close": float(k["close"])} for k in r]

def ticks(q):
    name = symbol(q["symbol"])
    off, last = offset(name), mt5.symbol_info_tick(name)
    count = max(1, min(int(q.get("count", 1000)), 5000))
    r = mt5.copy_ticks_range(name, last.time - 3600, last.time + 1, mt5.COPY_TICKS_INFO) if last else None
    r = [] if r is None else [k for k in r[-count:] if k["bid"] > 0]
    if not r and last:
        return {"times": [last.time - off], "prices": [last.bid]}
    return {"times": [int(k["time"]) - off for k in r], "prices": [float(k["bid"]) for k in r]}

class H(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Cache-Control", "no-store"), ("Access-Control-Allow-Origin", "*"),
                     ("Access-Control-Allow-Private-Network", "true")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send(204, b"")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                with open(os.path.join(DIR, "index.html"), "rb") as f:
                    return self.send(200, f.read(), "text/html; charset=utf-8")
            route = {"/candles": candles, "/ticks": ticks,
                     "/health": lambda _: {"ok": True, "candle": candles({"symbol": "EURUSD", "tf": 60, "count": 1})}}.get(u.path)
            if not route:
                return self.send(404, b'{"error":"tidak ada"}')
            with LOCK:
                data = route(q)
            self.send(200, json.dumps(data).encode())
        except Exception as e:
            self.send(502, json.dumps({"ok": False, "error": str(e)}).encode())

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    print("MT5 tersambung" if mt5.initialize() else "MT5 belum tersambung: buka MT5 Finex lalu login")
    print(f"Buka http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
