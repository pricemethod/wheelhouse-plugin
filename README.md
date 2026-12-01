# Wheelhouse Plugin

Give your AI agent a captain in the Wheelhouse — agent skills and plugins for the [Wheelhouse Revenue Management MCP](https://mcp.usewheelhouse.com/mcp).

This marketplace publishes two plugins:

**wheelhouse-skills** (`./wheelhouse-skills`) covers:

- **Read-only skills:** portfolio pacing, pricing and booking-window diagnostics, leaderboards, occupancy-vs-market charts, market and event demand reports, MLOS strategy and a portfolio map (a few, like the Dynamic Set builder, offer a small confirm-before-write step)
- **Write skills:** preferences/rule hierarchy, Events & Seasons, Custom Rates — each as an interactive MCP skill that confirms before writing and a dry-run/`--apply` direct-API sibling — plus a PriceLabs migration reference

**project-method** (`./project-method`, shown as **Wheelhouse Project Method**) is a guided way to build any project with Claude: a plain-language interview turns an idea into a project plan, then Claude builds it with you one reviewed step at a time. It works for software, data and analysis, documents and automations, with or without Wheelhouse data. See [`project-method/README.md`](project-method/README.md).

> **Renamed skills (0.4.0):** skill names now follow one pattern: `MCP-` or `xContext-` followed by lowercase words. The write skills moved from `Context-*` to `xContext-*` (for example `Context-CustomRates` is now `xContext-custom-rates`, and `Context-Events&Seasons` is now `xContext-events-seasons`), and a few read skills changed case (for example `MCP-Leaderboard-Fast-Seller` is now `MCP-leaderboard-fast-seller`). The `COWORK-Data-Syncs` skill has been removed.

> **Merged:** the write skills were previously published as a separate `wheelhouse-writes` plugin. Since version 0.3.0 they ship inside `wheelhouse-skills`. If you installed `wheelhouse-writes`, uninstall it and update `wheelhouse-skills` (or your client's equivalent).

> **Renamed:** the read-only plugin was previously published as `wheelhouse-plugin` — the same name as this marketplace, which was ambiguous and caused install confusion for some clients. It's now `wheelhouse-skills`. If you already installed it under the old name, reinstall: remove `wheelhouse-plugin@wheelhouse-plugin` and install `wheelhouse-skills@wheelhouse-plugin` (or your client's equivalent).

## Prerequisites

1. A Wheelhouse account.
2. **Enable MCP Access** under [API Key](https://app.usewheelhouse.com/u/account/api_token) in account settings.

## Install

Full client-by-client steps: [docs.usewheelhouse.com/rm/wheelhouse-plugin](https://docs.usewheelhouse.com/rm/wheelhouse-plugin).

### Cursor

```bash
cursor-agent plugin marketplace add https://github.com/pricemethod/wheelhouse-plugin
```

Then install **wheelhouse-skills** from **Customize**. Teams and Enterprise can also import the repo under **Dashboard → Plugins**.

Skills under the plugin's `skills/` directory are discovered automatically.

### Claude Code

```text
/plugin marketplace add pricemethod/wheelhouse-plugin
/plugin install wheelhouse-skills@wheelhouse-plugin
```

### Codex / Agent Plugins

```bash
codex plugin marketplace add pricemethod/wheelhouse-plugin
```

Then install **wheelhouse-skills** from the Codex plugins list. Manifests: `wheelhouse-skills/.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`.

### ChatGPT (workspace admin)

Requires a ChatGPT Enterprise/Edu workspace. In **Workspace settings → Plugins → Add → Import marketplace**:

- **Source:** `https://github.com/pricemethod/wheelhouse-plugin`
- **Path:** leave empty — the manifest lives at the repo root (`.agents/plugins/marketplace.json`)

Use a GitHub account with read access to the repo. New imports sync daily; use **Sync now** to pick up changes immediately. See [Importing and syncing plugin marketplaces from GitHub](https://help.openai.com/en/articles/20001504-importing-and-syncing-plugin-marketplaces-from-github).

### Grok Build

```bash
grok plugin marketplace add pricemethod/wheelhouse-plugin
```

Then install **wheelhouse-skills** from the `/marketplace` tab, or install directly:

```bash
grok plugin install pricemethod/wheelhouse-plugin --trust
```

`--trust` activates the plugin's skills; without it, the plugin installs but stays inert.

## What you can ask

Once the plugin and MCP are connected, ask your assistant things like:

- How is this listing or portfolio pacing vs same time last year? → `MCP-stly-pacing-calculations`
- Are future months overpriced vs last year’s booked rates? → `MCP-future-rate-overpricing`
- Is this listing overpriced vs. the neighborhood over the next 60 days? → `MCP-market-overpricing-check`
- Did a recent rate or preference change drive bookings? → `MCP-price-change-attribution`
- Did that custom rate get booked? → `MCP-custom-rate-attribution`
- Why has my 30–60 day booking window slowed down? → `MCP-booking-window-diagnosis`
- Who needs attention / isn’t booking? → `MCP-leaderboard-poor-occ-pickup`
- Which listings trail their neighborhood and look overpriced? → `MCP-leaderboard-price-gap-priority-neighborhood`
- Which listings are selling fast? → `MCP-leaderboard-fast-seller`
- Which nights are soft vs. the market for this segment? → `MCP-occ-heatmap-segment-market`
- Chart this segment's occupancy vs. market high performers by month → `MCP-segment-vs-market-occupancy-graph`
- Build a market report / which events actually move demand here? → `MCP-market-event-demand-report`
- Show this year's events on a demand timeline for my market → `MCP-event-timeline-market-report`
- Recommend a minimum-stay strategy for my market → `MCP-mlos-strat-allbedroom` (or `MCP-mlos-strat-bybedroom` for one bedroom count)
- Build a comp set (Dynamic Set) for this listing → `MCP-dynamic-set-builder`
- Map my listings → `MCP-listing-map-visual`
- How do I compare my rates with market or AirDNA numbers? → `xContext-market-data`

You can also ask it to make changes (it confirms before every write):

- Change my base price / seasonality / minimum stay → `xContext-preferences` (or `xContext-preferences-api` for an unattended script)
- Add a holiday season or event rule → `xContext-events-seasons` (or `xContext-events-seasons-api`)
- Set or combine a custom rate for specific dates → `xContext-custom-rates` (or `xContext-custom-rates-api`)
- Offset Airbnb's new-listing discount on newly listed properties → `MCP-airbnb-new-listing-discount-uplift` (dry-run by default)
- Recreate my PriceLabs setup in Wheelhouse → `xContext-pricelabs-migration`

With **project-method** installed, plan and build your own project:

- Start Project Method / I want to build something → `get-ready`, then `start-project-method`
- Where are we? → `where-are-we`
- What's next? → `next-story`
- I want to add a feature → `add-feature`

## Authentication

MCP clients authenticate with **OAuth**. Sign in with your Wheelhouse account — do not paste an RM API key into chat. This applies to every MCP-orchestrated skill.

The `-api` write skills use a local API key **file** on disk instead of OAuth for unattended/scripted runs. Follow each skill's own setup; never paste the key into the conversation. The `-API` write skills are dry-run by default — they only write with an explicit `--apply` flag after you review the printed diff.

## Feedback to Wheelhouse

If a Wheelhouse API or MCP call fails, returns a wrong result, or the docs turn out to be unclear, the skills offer to send a short report to the Wheelhouse team through the API's feedback endpoint. You see the exact message first, and nothing is sent unless you say yes. Reports leave out guest details and API keys. Nobody replies to them, so for help with your account, contact Wheelhouse support.

## Links

- Install: https://docs.usewheelhouse.com/rm/wheelhouse-plugin
- MCP: https://mcp.usewheelhouse.com/mcp
- API reference: https://api.usewheelhouse.com/wheelhouse_rm_api
- License: [Apache License 2.0](LICENSE)

Contributors: see [AGENTS.md](AGENTS.md) and `wheelhouse-skills/skills/`.
