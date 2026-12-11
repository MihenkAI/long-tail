#!/usr/bin/env python3
"""Long Tail: KOL calls on small Solana tokens, checked with CoinGecko onchain data.

Built for Long Tail, the CoinGecko API x Superteam hackathon on Solana (Trading & Financial Markets track).
Live: https://app.mihenkai.com/long-tail

Input   a JSON file of KOL calls on Solana tokens (who called which mint, when, the post text and the price move
        1h / 4h / 24h after the post). Mihenk AI produces this from crypto KOLs' posts on X, Telegram and YouTube;
        sample_calls.json is a small sample.
Enrich  each token with the CoinGecko API (onchain endpoints, network "solana"):
          GET /onchain/networks/solana/tokens/multi/{addresses}?include=top_pools
          GET /onchain/networks/solana/tokens/{address}/info
          GET /onchain/networks/solana/tokens/{address}/top_holders?holders=10
Output  site/longtail.json and a static site: site/index.html (all tokens) and site/token/<mint>.html (one token),
        with plain checks that turn the numbers into warnings and "Data by Coingecko API" attribution.

Usage   cp .env.example .env    # put your CoinGecko API key in it
        python3 longtail.py --calls sample_calls.json --out site
        open site/index.html
Only the Python standard library is used. The key is read from the environment or .env and is never written out.
"""
import argparse
import datetime
import html
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_SIZE = 100e6         # "long tail": market cap (or FDV when there is no market cap) under $100M
MIN_ACCOUNTS = 2         # a token needs calls from at least 2 different accounts
LIST_MAX = 25            # tokens that get /info and /top_holders
ATTRIBUTION = "https://www.coingecko.com/en/api"
MINT = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")
e = html.escape


# ---------------------------------------------------------------- CoinGecko API

def load_env(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


class CoinGecko:
    """Pro / Analyst keys use pro-api.coingecko.com; a Demo key (COINGECKO_PLAN=demo) uses api.coingecko.com.
    top_holders needs the Analyst plan or higher; without it the holder checks are skipped."""

    def __init__(self, key, plan="pro"):
        self.key, self.demo = key, plan.lower() == "demo"
        self.base = "https://api.coingecko.com/api/v3" if self.demo else "https://pro-api.coingecko.com/api/v3"
        self.calls = 0

    def get(self, path, params=None, tries=3):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        header = "x-cg-demo-api-key" if self.demo else "x-cg-pro-api-key"
        req = urllib.request.Request(url, headers={header: self.key, "accept": "application/json", "User-Agent": "long-tail/1.0"})
        for i in range(tries):
            try:
                self.calls += 1
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as x:
                if x.code in (429, 500, 502, 503, 504) and i < tries - 1:
                    time.sleep(2 + 3 * i)
                    continue
                print(f"coingecko {x.code} {path.split('?')[0][:70]}", file=sys.stderr)
                return None
            except Exception as x:
                if i < tries - 1:
                    time.sleep(2)
                    continue
                print(f"coingecko error {type(x).__name__}", file=sys.stderr)
                return None
        return None


def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


# ---------------------------------------------------------------- copy-paste groups

_STRIP = re.compile(r"https?://\S+|\b0x[a-fA-F0-9]{40}\b|(?<![A-Za-z0-9])[1-9A-HJ-NP-Za-km-z]{32,44}(?![A-Za-z0-9])"
                    r"|\$[A-Za-z][A-Za-z0-9]*|@\w+|#\w+")


def copy_key(text, min_chars=40, prefix=100):
    """The first 100 characters of a post without links, addresses, $tickers, @mentions, #tags and punctuation.
    Copies of one promo template differ at the end (cut off, address moved), so only the start is compared."""
    t = _STRIP.sub(" ", text or "").lower()
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:prefix] if len(t) >= min_chars else ""


def independent_sources(calls):
    """Accounts linked by an identical promo text form one group (union-find). Returns a list of sets of handles."""
    parent = {}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_text = {}
    for c in calls:
        parent.setdefault(c["handle"], c["handle"])
        k = copy_key(c.get("text"))
        if k:
            by_text.setdefault(k, set()).add(c["handle"])
    for handles in by_text.values():
        hs = sorted(handles)
        for other in hs[1:]:
            a, b = root(hs[0]), root(other)
            if a != b:
                parent[b] = a
    groups = {}
    for h in parent:
        groups.setdefault(root(h), set()).add(h)
    return list(groups.values())


# ---------------------------------------------------------------- checks

def money(v):
    if v is None:
        return "n/a"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"${v / div:.1f}{suf}".replace(".0" + suf, suf)
    return f"${v:,.0f}"


def age(hours):
    if hours is None:
        return "n/a"
    return f"{hours:.0f}h" if hours < 48 else f"{hours / 24:.0f}d"


def checks(t):
    """Plain rules on CoinGecko data and the call data. Returns [(level, text)], level 'red' or 'amber'."""
    out = []
    liq = t.get("liq")
    if liq is not None:
        if liq < 20_000:
            out.append(("red", f"Liquidity is only {money(liq)}: a small sell moves the price a lot"))
        elif liq < 50_000:
            out.append(("amber", f"Thin liquidity: {money(liq)}"))
    if t.get("mint_auth") == "yes":
        out.append(("red", "Mint authority is still on: more tokens can be created"))
    if t.get("freeze_auth") == "yes":
        out.append(("red", "Freeze authority is on: wallets can be frozen"))
    if t.get("honeypot") == "yes":
        out.append(("red", "Flagged as a honeypot: buyers may not be able to sell"))
    top = t.get("top10_ex_pool")
    if top is not None:
        if top >= 50:
            out.append(("red", f"The 10 largest wallets (pool excluded) hold {top:.0f}%"))
        elif top >= 30:
            out.append(("amber", f"The 10 largest wallets (pool excluded) hold {top:.0f}%"))
    dev = t.get("dev_pct")
    if dev is not None and dev >= 5:
        out.append(("amber", f"The creator's wallet holds {dev:.0f}%"))
    pool_age = (t.get("pool") or {}).get("age_h")
    if pool_age is not None and pool_age < 72:
        out.append(("amber", f"Main pool opened {age(pool_age)} ago"))
    copied = t.get("copy_accounts", 0)
    if copied >= 3:
        lvl = "red" if copied * 2 > t["accounts"] else "amber"
        texts = t.get("copy_n", 1)
        out.append((lvl, f"{copied} of {t['accounts']} accounts posted copy-paste promo text"
                         + (f" ({texts} different texts)" if texts > 1 else "")))
    m24 = t.get("med24")
    if m24 is not None and m24 <= -30:
        out.append(("amber", f"Median move 24h after the calls: {m24:.0f}%"))
    return out


def level(ch):
    if any(lv == "red" for lv, _ in ch) or len(ch) >= 3:
        return "high"
    return "some" if ch else "none"


# ---------------------------------------------------------------- build

def build(calls, cg):
    by_mint = {}
    for c in calls:
        if MINT.match(c.get("mint") or ""):
            by_mint.setdefault(c["mint"], []).append(c)
    cand = [(m, L) for m, L in by_mint.items() if len({c["handle"] for c in L}) >= MIN_ACCOUNTS]
    cand.sort(key=lambda p: (-len({c["handle"] for c in p[1]}), -len(p[1])))

    market = {}
    for i in range(0, len(cand), 30):
        batch = [m for m, _ in cand[i:i + 30]]
        j = cg.get("/onchain/networks/solana/tokens/multi/" + ",".join(batch), {"include": "top_pools"}) or {}
        pools = {p["id"]: p.get("attributes") or {} for p in j.get("included") or [] if p.get("type") == "pool"}
        for d in j.get("data") or []:
            a = d.get("attributes") or {}
            rel = ((d.get("relationships") or {}).get("top_pools") or {}).get("data") or []
            market[a.get("address")] = (a, pools.get(rel[0]["id"]) if rel else None, len(rel))

    tokens = []
    for mint, L in cand:
        if mint not in market:
            continue
        a, pool, npools = market[mint]
        sym = (a.get("symbol") or "").upper().lstrip("$")
        # a call identified only by an address in the post must use the same ticker as CoinGecko's symbol
        L = [c for c in L if c.get("identified_by") == "measurement" or (c.get("ticker") or "").upper() == sym]
        accounts = {c["handle"] for c in L}
        if len(accounts) < MIN_ACCOUNTS:
            continue
        mcap, fdv = num(a.get("market_cap_usd")), num(a.get("fdv_usd"))
        size = mcap or fdv
        if size is None or size > MAX_SIZE:
            continue
        p = {}
        if pool:
            created, age_h = pool.get("pool_created_at"), None
            if created:
                try:
                    age_h = (time.time() - datetime.datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()) / 3600
                except ValueError:
                    pass
            tx = (pool.get("transactions") or {}).get("h24") or {}
            ch = pool.get("price_change_percentage") or {}
            p = dict(name=pool.get("name"), created=created, age_h=age_h, buys=tx.get("buys"), sells=tx.get("sells"),
                     chg1=num(ch.get("h1")), chg24=num(ch.get("h24")))
        groups = independent_sources(L)
        group_of = {h: len(g) for g in groups for h in g}
        copy_groups = [g for g in groups if len(g) >= 3]
        L.sort(key=lambda c: (c["date"], c["time_utc"]))
        d24 = [(-c["move_24h_pct"] if c.get("side") == "short" else c["move_24h_pct"]) for c in L if c.get("move_24h_pct") is not None]
        tokens.append(dict(
            mint=mint, sym=sym, name=a.get("name") or sym, price=num(a.get("price_usd")), mcap=mcap, fdv=fdv, size=size,
            liq=num(a.get("total_reserve_in_usd")), vol24=num((a.get("volume_usd") or {}).get("h24")), pool=p, npools=npools,
            calls=[dict(c, same=group_of.get(c["handle"], 1)) for c in L], accounts=len(accounts), sources=len(groups),
            copy_accounts=sum(len(g) for g in copy_groups), copy_n=len(copy_groups), first=L[0],
            med1=median([c.get("move_1h_pct") for c in L]), med4=median([c.get("move_4h_pct") for c in L]),
            med24=median([c.get("move_24h_pct") for c in L]), dir_n=len(d24), dir_win=sum(1 for v in d24 if v > 0)))

    tokens.sort(key=lambda t: (-t["sources"], -t["accounts"], -len(t["calls"])))
    tokens = tokens[:LIST_MAX]
    for t in tokens:
        info = ((cg.get(f"/onchain/networks/solana/tokens/{t['mint']}/info") or {}).get("data") or {}).get("attributes") or {}
        hold = info.get("holders") or {}
        logo = info.get("image_url") or ""
        t.update(logo="" if "missing" in logo else logo, holders=hold.get("count"),
                 top10=num((hold.get("distribution_percentage") or {}).get("top_10")),
                 mint_auth=info.get("mint_authority"), freeze_auth=info.get("freeze_authority"),
                 honeypot=info.get("is_honeypot"), dev_pct=num(info.get("developer_holding_percentage")))
        th = ((cg.get(f"/onchain/networks/solana/tokens/{t['mint']}/top_holders", {"holders": 10}) or {}).get("data") or {}).get("attributes") or {}
        t["top"] = [dict(rank=x.get("rank"), address=x.get("address"), label=x.get("label") or "",
                         pct=num(x.get("percentage")), usd=num(x.get("value"))) for x in (th.get("holders") or [])[:10]]
        non_pool = [x["pct"] for x in t["top"] if x["pct"] is not None and x["label"].upper() != "LP"]
        t["top10_ex_pool"] = sum(non_pool) if non_pool and sum(non_pool) > 0 else None
        t["checks"] = checks(t)
        t["level"] = level(t["checks"])
    return dict(updated=time.strftime("%d %b %Y, %H:%M UTC", time.gmtime()), tokens=tokens,
                n_calls=sum(len(t["calls"]) for t in tokens), n_high=sum(1 for t in tokens if t["level"] == "high"),
                coingecko_requests=cg.calls)


# ---------------------------------------------------------------- static site

CSS = """body{margin:0;background:#f6f7fb;color:#16183a;font:15px/1.55 system-ui,-apple-system,Segoe UI,Manrope,sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 18px}h1{font-size:30px;margin:0 0 6px}h2{font-size:19px;margin:28px 0 8px}
p.lead{color:#3c4068;max-width:80ch}a{color:#0b8f7a}.dim{color:#7a7fa6}.up{color:#0b8f7a}.dn{color:#d23c3c}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin:14px 0}
.kpi{background:#fff;border:1px solid #e1e4f2;border-radius:12px;padding:12px 14px}.kpi span{display:block;font-size:12px;color:#7a7fa6}
.kpi b{display:block;font-size:22px}.kpi small{font-size:12px;color:#7a7fa6}
.tb{overflow-x:auto;background:#fff;border:1px solid #e1e4f2;border-radius:12px}table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 10px;border-bottom:1px solid #eef0f8;text-align:left;white-space:nowrap}th{font-size:12px;color:#7a7fa6}td.r,th.r{text-align:right}
.p{display:inline-block;font-size:11.5px;font-weight:700;padding:2px 9px;border-radius:999px}.red{background:#fde8e8;color:#c22}
.amb{background:#fff4d6;color:#a06b00}.ok{background:#e2f7f2;color:#0b8f7a}.logo{width:24px;height:24px;border-radius:50%;vertical-align:middle;margin-right:6px}
ul.ck{list-style:none;padding:0}ul.ck li{padding:7px 0 7px 20px;position:relative;border-bottom:1px solid #eef0f8}
ul.ck li:before{content:'';position:absolute;left:3px;top:15px;width:9px;height:9px;border-radius:50%}
ul.ck li.red:before{background:#d23c3c}ul.ck li.amber:before{background:#e0a100}ul.ck li.ok:before{background:#0b8f7a}
.mono{font-family:ui-monospace,Menlo,monospace;font-size:12px;color:#7a7fa6;word-break:break-all}.attr{margin-top:20px;font-size:13px}"""


def pct(v, d=0):
    if v is None:
        return "<span class='dim'>n/a</span>"
    v = round(v, d) or 0.0
    return f"<span class='{'up' if v >= 0 else 'dn'}'>{'+' if v > 0 else ''}{v:.{d}f}%</span>"


def pill(t):
    n = len(t["checks"])
    cls = {"high": "red", "some": "amb"}.get(t["level"], "ok")
    return f"<span class='p {cls}'>{f'{n} warning' + ('s' if n != 1 else '') if n else 'No warnings'}</span>"


def page(title, body, updated):
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)}</title><style>{CSS}</style></head><body><main>{body}"
            f"<p class='attr'>Updated {e(updated)}. KOL calls: Mihenk AI. <a href='{ATTRIBUTION}'>Data by Coingecko API</a>. "
            f"Information, not investment advice.</p></main></body></html>")


def site(data, out):
    os.makedirs(os.path.join(out, "token"), exist_ok=True)
    rows = []
    for i, t in enumerate(data["tokens"], 1):
        logo = f"<img class='logo' src='{e(t['logo'])}' alt=''>" if t.get("logo") else ""
        top = "n/a" if t.get("top10_ex_pool") is None else "%.0f%%" % t["top10_ex_pool"]
        rows.append(f"<tr><td class='dim'>{i}</td><td><a href='token/{e(t['mint'])}.html'>{logo}<b>${e(t['sym'])}</b></a> <span class='dim'>{e(t['name'])}</span></td>"
                    f"<td class='r'>{money(t['size'])}</td><td class='r'>{money(t['liq'])}</td><td class='r'>{top}</td>"
                    f"<td class='r'>{age((t['pool'] or {}).get('age_h'))}</td><td class='r'>{t['accounts']} <span class='dim'>· {t['sources']} src</span></td>"
                    f"<td class='r'>{pct(t['med24'])}</td><td>{pill(t)}</td></tr>")
    body = (f"<h1>Long Tail: KOL calls on small Solana tokens</h1><p class='lead'>Small Solana tokens (under $100M) that crypto KOLs called, "
            f"checked with CoinGecko onchain data: liquidity, the main pool and its age, holders and the 10 largest wallets, mint and freeze "
            f"authority. Next to it: how many accounts called each token, how many posted the same promo text, and the price move after the calls.</p>"
            f"<div class='kpis'><div class='kpi'><span>Tokens</span><b>{len(data['tokens'])}</b></div><div class='kpi'><span>KOL calls</span><b>{data['n_calls']}</b></div>"
            f"<div class='kpi'><span>Serious warnings</span><b>{data['n_high']}</b></div></div>"
            f"<div class='tb'><table><tr><th>#</th><th>Token</th><th class='r'>Market cap</th><th class='r'>Liquidity</th><th class='r'>Top 10 wallets</th>"
            f"<th class='r'>Pool age</th><th class='r'>Accounts</th><th class='r'>24h after calls</th><th>Checks</th></tr>{''.join(rows)}</table></div>")
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(page("Long Tail", body, data["updated"]))
    for t in data["tokens"]:
        p = t["pool"] or {}
        ck = "".join(f"<li class='{lv}'>{e(tx)}</li>" for lv, tx in t["checks"]) or "<li class='ok'>No warnings from these checks.</li>"
        calls = "".join(
            f"<tr><td>@{e(c['handle'])}{' <span class=dim>· same text as %d other(s)</span>' % (c['same'] - 1) if c['same'] > 1 else ''}</td>"
            f"<td><a href='{e(c.get('post_url') or '#')}'>{e(c['date'])} {e(c['time_utc'])}</a></td>"
            f"<td class='r'>{pct(c.get('move_1h_pct'), 1)}</td><td class='r'>{pct(c.get('move_4h_pct'), 1)}</td><td class='r'>{pct(c.get('move_24h_pct'), 1)}</td></tr>"
            for c in t["calls"])
        tops = "".join(f"<tr><td class='dim'>{x['rank']}</td><td class='mono'>{e(x['address'] or '')}</td><td>{e(x['label'])}</td>"
                       f"<td class='r'>{'n/a' if x['pct'] is None else '%.2f%%' % x['pct']}</td><td class='r'>{money(x['usd'])}</td></tr>" for x in t["top"])
        body = (f"<p><a href='../index.html'>← Long Tail</a></p><h1>${e(t['sym'])} <span class='dim'>{e(t['name'])}</span> {pill(t)}</h1>"
                f"<div class='mono'>{e(t['mint'])}</div><div class='kpis'>"
                f"<div class='kpi'><span>Market cap</span><b>{money(t['size'])}</b></div><div class='kpi'><span>Liquidity</span><b>{money(t['liq'])}</b>"
                f"<small>{t['npools']} pool(s) · {e(p.get('name') or 'n/a')}</small></div><div class='kpi'><span>Volume 24h</span><b>{money(t['vol24'])}</b>"
                f"<small>buys / sells {p.get('buys', 'n/a')} / {p.get('sells', 'n/a')}</small></div><div class='kpi'><span>Holders</span><b>{t.get('holders') or 'n/a'}</b></div>"
                f"<div class='kpi'><span>Main pool age</span><b>{age(p.get('age_h'))}</b></div></div><h2>Checks</h2><ul class='ck'>{ck}</ul>"
                f"<h2>KOL calls</h2><p class='dim'>{t['accounts']} accounts, {t['sources']} independent sources · median 24h after the calls {pct(t['med24'])}</p>"
                f"<div class='tb'><table><tr><th>KOL</th><th>Posted (UTC)</th><th class='r'>1h</th><th class='r'>4h</th><th class='r'>24h</th></tr>{calls}</table></div>"
                f"<h2>10 largest wallets</h2><div class='tb'><table><tr><th>#</th><th>Wallet</th><th>Label</th><th class='r'>Share</th><th class='r'>Value</th></tr>{tops}</table></div>")
        open(os.path.join(out, "token", t["mint"] + ".html"), "w", encoding="utf-8").write(page(f"${t['sym']} · Long Tail", body, data["updated"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--calls", default="sample_calls.json", help="JSON file of KOL calls (see sample_calls.json)")
    ap.add_argument("--out", default="site", help="output folder for longtail.json and the static pages")
    a = ap.parse_args()
    load_env()
    key = os.environ.get("COINGECKO_API_KEY", "")
    if not key:
        sys.exit("Set COINGECKO_API_KEY (copy .env.example to .env).")
    calls = json.load(open(a.calls, encoding="utf-8"))["calls"]
    data = build(calls, CoinGecko(key, os.environ.get("COINGECKO_PLAN", "pro")))
    os.makedirs(a.out, exist_ok=True)
    json.dump(data, open(os.path.join(a.out, "longtail.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    site(data, a.out)
    print(f"{len(data['tokens'])} tokens, {data['n_calls']} calls, {data['n_high']} with serious warnings, "
          f"{data['coingecko_requests']} CoinGecko requests -> {a.out}/index.html")
    for t in data["tokens"]:
        print(f"  ${t['sym']:<10} {t['accounts']:>3} accounts {t['sources']:>3} sources  liq {money(t['liq']):>7}  {len(t['checks'])} checks")


if __name__ == "__main__":
    main()
