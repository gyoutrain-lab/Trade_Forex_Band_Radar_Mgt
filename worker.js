// Perantara COMEX milik sendiri (Cloudflare Workers, paket gratis)
export default {
  async fetch(req) {
    const s = new URL(req.url).searchParams.get("s");
    if (s !== "GC" && s !== "SI") return new Response("Pakai ?s=GC atau ?s=SI", { status: 400 });
    const r = await fetch(`https://query1.finance.yahoo.com/v8/finance/chart/${s}=F?interval=1m&range=1d`, {
      headers: { "User-Agent": "Mozilla/5.0" },
      cf: { cacheTtl: 60, cacheEverything: true }
    });
    return new Response(r.body, {
      status: r.status,
      headers: { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json" }
    });
  }
};
