# Fantasy Football Auction Draft Tools

Two tools for dominating your fantasy football auction draft:

1. **Pre-Draft Analytics Engine** — Python pipeline that turns player projections + your league settings into auction dollar values using Value Over Replacement (VOR) methodology.
2. **Live Draft Overlay** — Browser-based dashboard for real-time inflation tracking, bid recommendations, and nomination strategy during the draft.

No paid subscriptions. No server required. Everything runs locally.

## Quick Start

```bash
# 1. Set up Python environment (one-time)
python3 -m venv venv
source venv/bin/activate
pip install numpy scikit-learn

# 2. (Optional) Edit league_settings.json and projections.csv for your league

# 3. Generate player valuations
python generate_values.py

# 4. Open draft_overlay.html in your browser and load values.json
```

## How It Works

The analytics engine calculates fantasy points from projected stats, determines position-specific replacement levels, computes VOR for every player, and converts that into auction dollar values scaled to your league's total budget. It applies scarcity premiums for thin positions and uses k-means clustering to assign value tiers.

The draft overlay consumes the engine's output and provides live inflation-adjusted values as you record picks during the auction.

## Files

| File | Description |
|------|-------------|
| `generate_values.py` | Analytics engine CLI — run this to produce valuations |
| `projections.csv` | Player projections input (swap in your own data) |
| `league_settings.json` | League config — teams, budget, scoring, roster |
| `draft_overlay.html` | Live draft day dashboard (open in browser) |
| `values.json` | Engine output — player values for the overlay |
| `values.csv` | Engine output — spreadsheet-friendly format |
| `instructions.txt` | Detailed usage guide, customization tips, data refresh steps |

## Customization

- **Scoring**: Edit `league_settings.json` — supports PPR, Half PPR, and Standard
- **Projections**: Replace `projections.csv` with data from FantasyPros, ESPN, NFL.com, etc.
- **Replacement levels**: Add `replacement_overrides` in settings to tune position values
- **Multiple leagues**: Run the engine with different settings files per league

See `instructions.txt` for full details.
