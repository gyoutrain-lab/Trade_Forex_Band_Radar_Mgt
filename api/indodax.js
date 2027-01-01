const IZIN = new Set(["api/summaries", "tradingview/history_v2"]);

export default async function handler(req, res) {
  res.setHeader("Access-Control-Allow-Origin", "*");
  if (req.method === "OPTIONS") return res.status(204).end();
  const { p, ...q } = req.query;
  if (!IZIN.has(p)) return res.status(400).json({ error: "alamat tidak diizinkan" });
  try {
    const qs = new URLSearchParams(q).toString();
    const r = await fetch("https://indodax.com/" + p + (qs ? "?" + qs : ""), {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(9000),
    });
    const body = await r.text();
    res.setHeader("Content-Type", r.headers.get("content-type") || "application/json");
    res.setHeader("Cache-Control", r.ok ? "s-maxage=15" : "no-store");
    return res.status(r.status).send(body);
  } catch (e) {
    return res.status(502).json({ error: e.message });
  }
}
