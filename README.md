# Long Tail: KOL calls on small Solana tokens, checked with CoinGecko onchain data

**Live:** https://app.mihenkai.com/long-tail
**Demo video (2 min 24 s):** https://youtu.be/u3ndQJRuLrA
**Track:** Trading & Financial Markets · [Long Tail](https://superteam.fun/earn/hackathon/long-tail), the CoinGecko API x Superteam hackathon on Solana
**Built by:** [Mihenk AI](https://mihenkai.com)

![Long Tail list](docs/1-list.png)

## The problem

Crypto KOLs (influencers) call small Solana tokens every day, and traders buy within minutes of the post. Two questions decide whether that buy is a trap, and both are hard to answer in time:

1. **Is the token safe to hold?** How deep is the liquidity, who holds the supply, can more tokens be minted or wallets be frozen, how old is the pool?
2. **Is the hype real?** Did many people call it, or did one promo text get pasted by many accounts? And what did the price do after the earlier calls?

Long Tail answers both on one screen, for every small Solana token KOLs called in the last 7 days.

## What it does

Every 30 minutes, Long Tail takes the last 7 days of KOL calls on Solana tokens under $100M market cap that at least 2 accounts called. For each token it:

1. **Asks the CoinGecko API** for the market and pool data, holders, the 10 largest wallets, mint and freeze authority, the honeypot flag and the creator's holding.
2. **Puts that next to the call record:** how many accounts called it, how many independent sources that is (accounts that posted the same promo text count as one), who called it first, and the median price move 1h, 4h and 24h after the calls.
3. **Turns the numbers into plain warnings** (rules below). A warning is a rule on numbers, not a verdict on the project.
4. **Links to a one-tap buy** on Mihenk: the user swaps from their own Solana wallet through Jupiter. Mihenk never holds funds.

A token page shows every call (with the copy-paste groups marked), every check and the 10 largest wallets.

![Token page: checks](docs/2-token-checks.png)

## How Coingecko API is used

All data is onchain data on the `solana` network, from the Pro API (`https://pro-api.coingecko.com/api/v3`, Analyst plan).

| Endpoint | What we use | Where it shows |
|---|---|---|
| `GET /onchain/networks/solana/tokens/multi/{addresses}?include=top_pools` | price, FDV, market cap, total liquidity, 24h volume; the main pool's name, creation time, 24h buys and sells, 1h and 24h price change | list columns, token header, "Thin liquidity" and "Main pool opened" checks |
| `GET /onchain/networks/solana/tokens/{address}/info` | holder count and distribution, mint authority, freeze authority, honeypot flag, creator holding, logo | token header, "Mint authority", "Freeze authority", "Honeypot", "Creator" checks |
| `GET /onchain/networks/solana/tokens/{address}/top_holders?holders=10` | the 10 largest wallets with labels (LP = the pool), share of supply and value | "10 largest wallets" table, concentration check (pool excluded) |

The multi endpoint takes up to 30 addresses per request, so one refresh costs about 3 requests for market data plus 2 per listed token: roughly 50 requests every 30 minutes. Every screen that shows this data says **Data by Coingecko API** with a link to coingecko.com/en/api.

## How Solana is used

- **Solana onchain data:** token mints, pools, holders and authorities on Solana, all through the CoinGecko onchain endpoints.
- **Token identity is the Solana mint address.** A call counts only when the mint is known for sure: the address is in the post, or Mihenk's measurement matched it (the same address posted by 2+ KOLs with that ticker). A call identified only by an address in the post must also match CoinGecko's symbol for that mint. Ticker-only calls are skipped, because many Solana tokens share a ticker.
- **Wallet and transaction:** the Buy button opens Mihenk's buy page, where the user connects a Solana wallet (Phantom or any wallet) and signs a Jupiter swap from their own wallet.

![Buy from your own wallet](docs/4-buy.png)

## The checks

| Level | Rule |
|---|---|
| Red | Liquidity under $20K |
| Red | Mint authority still on |
| Red | Freeze authority on |
| Red | Flagged as a honeypot |
| Red | The 10 largest wallets, pool excluded, hold 50% or more |
| Red | More than half of the accounts posted copy-paste promo text |
| Amber | Liquidity under $50K |
| Amber | The 10 largest wallets, pool excluded, hold 30% or more |
| Amber | The creator's wallet holds 5% or more |
| Amber | The main pool is younger than 3 days |
| Amber | 3 or more accounts posted the same promo text |
| Amber | Median price move 24h after the calls is −30% or worse |

A token with any red rule, or 3 or more amber rules, shows as "serious warnings".

**Copy-paste grouping:** links, contract addresses, $tickers, @mentions, #tags and punctuation are removed from each post; if the first 100 characters of what is left are the same (and at least 40 characters long), the accounts are linked. Linked accounts form one group (union-find), and each group counts as one source.

## Run it yourself

Python 3.9 or newer, standard library only.

```bash
git clone https://github.com/MihenkAI/long-tail
cd long-tail
cp .env.example .env          # put your CoinGecko API key in .env
python3 longtail.py --calls sample_calls.json --out site
open site/index.html          # or xdg-open on Linux
```

- An **Analyst** (or higher) key gives everything, including the 10 largest wallets.
- With a **Demo** key, set `COINGECKO_PLAN=demo` in `.env`. The run uses the public API; top holders and some fields may be missing, and those checks are then skipped.
- `sample_calls.json` holds 98 KOL calls on 5 tokens, exported from Mihenk on 11 Dec 2026 (public posts). Market data is fetched live, so numbers change from run to run.

Output: `site/longtail.json`, `site/index.html` and one page per token in `site/token/`.

![Token page: calls and wallets](docs/3-token-calls-wallets.png)

### Input format

`sample_calls.json` → `{"calls": [...]}`, one object per call:

| Field | Meaning |
|---|---|
| `handle` | the KOL's account (X handle, or `t.me/<channel>` for Telegram) |
| `ticker` | the ticker in the post |
| `mint` | the Solana mint address |
| `identified_by` | `measurement` (Mihenk matched the mint) or `address_in_post` |
| `date`, `time_utc` | when the call was posted |
| `post_url` | link to the post |
| `text` | the post text (used for copy-paste grouping) |
| `side` | `long` or `short` |
| `move_1h_pct`, `move_4h_pct`, `move_24h_pct` | price move after the post, measured by Mihenk |

## What was built from 1 Dec

Mihenk AI existed before the hackathon: it reads crypto KOLs' posts on X, Telegram and YouTube, records every coin call and measures the price after it, and it has a one-tap buy page. Long Tail is a new, separate feature built on 11 Dec 2026:

- the `/long-tail` list and `/long-tail/<mint>` token pages,
- the CoinGecko onchain enrichment (multi + top pools, token info, top holders),
- the checks and the risk levels,
- the per-token view of copy-paste groups and the median move after calls,
- this repo: a standalone version of the pipeline with a static site.

The copy-paste rule reuses the one Mihenk added to its Gem radar on 9 Dec 2026. The live page runs the same rules inside Mihenk's server and reads Mihenk's database instead of `sample_calls.json`.

## Files

| File | |
|---|---|
| `longtail.py` | the pipeline: calls → CoinGecko → checks → `site/` |
| `sample_calls.json` | sample input |
| `.env.example` | settings (no real key) |
| `tools/mihenk_music.py` | synthesized background music for the demo video |
| `docs/` | screenshots |

## Data and attribution

Market, pool, holder and authority data: [Data by Coingecko API](https://www.coingecko.com/en/api). KOL calls and price moves after calls: Mihenk AI. Information, not investment advice.

## License

MIT
