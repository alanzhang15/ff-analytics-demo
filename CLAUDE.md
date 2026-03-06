# Fantasy Football Auction Draft Engine — Build Spec

## Overview

Build two complementary tools for dominating a fantasy football auction draft:

1. **Pre-Draft Analytics Engine** — A data pipeline that ingests free public projection data and league settings, then outputs dollar valuations for every draftable player using Value Over Replacement (VOR) methodology.
2. **Live Draft Overlay** — A real-time, interactive web application used *during* the auction draft that tracks spending, recalculates inflation-adjusted values on the fly, recommends bids, and suggests nomination strategy.

Both tools should be buildable by a single developer (or Claude) with no paid data subscriptions. All data sources must be freely available.

---

## Part 1: Pre-Draft Analytics Engine

### 1.1 Purpose

Take raw player projections and league configuration as inputs. Output a ranked list of every relevant player with a projected auction dollar value, position rank, value tier, and risk profile.

### 1.2 Data Sources (All Free / Public)

Use **consensus projections** aggregated from multiple free sources. Aggregation is statistically superior to any single projection set.

| Source | What It Provides | How to Access |
|--------|-----------------|---------------|
| FantasyPros ECR / Consensus Rankings | Aggregate ranks, projected stats | Scrape or download CSV from fantasypros.com/nfl/projections/ |
| NFL.com Fantasy Projections | Projected stats by position | Available at fantasy.nfl.com |
| ESPN Fantasy Projections | Projected stats, ADP | Available at espn.com/fantasy/football |
| FantasyPros Auction Values | Baseline auction values to validate against | fantasypros.com/nfl/auction-values/ |
| Historical ADP / Auction Values | Prior-year draft prices for trend analysis | fantasypros.com, sleeper, yahoo |

**Data format**: For each player, collect at minimum:
- Name, Team, Position
- Projected: Pass Yards, Pass TDs, INTs, Rush Yards, Rush TDs, Receptions, Receiving Yards, Receiving TDs, Fumbles Lost
- (Kickers: FGM by distance bucket, XPM)
- (DST: Sacks, INTs, Fumble Recoveries, TDs, Points Allowed tiers)

**Important**: The engine should accept a CSV or JSON file of projections so the user can swap in any projection source they prefer. Don't hard-code to a single provider.

### 1.3 League Settings Configuration

The engine must accept the following league parameters (provide sensible defaults):

```json
{
  "league_name": "Work League 2026",
  "num_teams": 12,
  "auction_budget": 200,
  "scoring": {
    "pass_yard": 0.04,
    "pass_td": 4,
    "interception": -2,
    "rush_yard": 0.1,
    "rush_td": 6,
    "reception": 1.0,
    "rec_yard": 0.1,
    "rec_td": 6,
    "fumble_lost": -2,
    "two_pt_conversion": 2
  },
  "roster": {
    "QB": 1,
    "RB": 2,
    "WR": 2,
    "TE": 1,
    "FLEX": 1,
    "K": 1,
    "DST": 1,
    "BENCH": 6
  },
  "flex_positions": ["RB", "WR", "TE"]
}
```

### 1.4 Valuation Model — Step by Step

#### Step 1: Calculate Fantasy Points

For each player, apply the scoring settings to their projected stats to get total projected fantasy points for the season.

```
fantasy_points = (pass_yards * 0.04) + (pass_tds * 4) + (rush_yards * 0.1) + ...
```

#### Step 2: Determine Replacement Level

Replacement level = the projected fantasy points of the *first player at each position who would go undrafted*. This depends on roster construction.

For a 12-team league with 1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX, 6 BENCH:
- Start by calculating how many players at each position will be rostered (starters + estimated bench allocation)
- The replacement player is the next one after those rostered players
- **FLEX complicates this**: Use an iterative approach — assign FLEX spots to whichever remaining player (RB/WR/TE) has the highest marginal value above their position's replacement level

**Recommended heuristic for replacement level**:
| Position | Replacement Level Player Rank |
|----------|-------------------------------|
| QB | QB × num_teams × ~1.2 (e.g., QB15 in 12-team) |
| RB | (RB starters + flex share) × num_teams × ~1.3 (e.g., RB37 in 12-team) |
| WR | (WR starters + flex share) × num_teams × ~1.3 (e.g., WR37 in 12-team) |
| TE | TE × num_teams × ~1.2 (e.g., TE15 in 12-team) |
| K | K × num_teams (e.g., K12) |
| DST | DST × num_teams (e.g., DST12) |

Allow the user to override replacement levels manually.

#### Step 3: Calculate Value Over Replacement (VOR)

```
VOR = player_projected_points - replacement_level_points[position]
```

Any player with VOR ≤ 0 is replacement-level and should cost $1.

#### Step 4: Convert VOR to Auction Dollars

```
total_league_money = num_teams × auction_budget
money_for_starters = total_league_money - (num_teams × bench_spots × $1)
   // Reserve $1 per bench spot since those are minimum-bid players

player_dollar_value = (player_VOR / sum_of_all_positive_VOR) × money_for_starters
```

Round to nearest dollar. Minimum value = $1 for any rosterable player.

#### Step 5: Apply Adjustments (Optional but Recommended)

- **Scarcity premium**: If a position is shallow (e.g., TE where only 3-5 players have meaningful value), apply a small multiplier (1.05–1.15x) to reflect that scarcity drives auction prices above raw value.
- **Consistency adjustment**: Players with high projected points but massive variance (boom/bust) can be flagged. Use prior-year weekly standard deviation if available.
- **Injury risk**: Flag players with significant injury histories. Don't auto-discount (the user should decide), but surface the information.

### 1.5 Output Format

The engine should produce:

**Primary output — Player Value Board (CSV + display)**:
| Rank | Player | Team | Pos | Proj Pts | VOR | Dollar Value | Tier | Risk Flag |
|------|--------|------|-----|----------|-----|-------------|------|-----------|
| 1 | [Player A] | KC | WR | 312.4 | 148.2 | $62 | 1 | — |
| 2 | [Player B] | SF | RB | 289.1 | 138.9 | $58 | 1 | Injury |
| ... | ... | ... | ... | ... | ... | ... | ... | ... |

**Secondary outputs**:
- Position-by-position rankings with dollar values
- Tier boundaries (use k-means clustering or natural breaks on VOR within each position to identify tiers — players within the same tier are roughly interchangeable)
- A "cheat sheet" summary: top targets by position, sleepers (high VOR relative to public ADP), and overvalued players (low VOR relative to public auction values)

### 1.6 Technology

- **Python preferred** for the analytics pipeline (pandas, numpy, scikit-learn for clustering)
- Accept input as CSV or JSON
- Output as CSV + optional JSON for consumption by the Draft Overlay
- Should be runnable as a CLI script: `python generate_values.py --projections projections.csv --settings league_settings.json --output values.json`

---

## Part 2: Live Draft Overlay

### 2.1 Purpose

A web-based dashboard used in real-time during the auction draft. It tells you:
- What each remaining player is *actually* worth right now (inflation-adjusted)
- Whether a current bid is a bargain or overpay
- Who to nominate next
- What your optimal remaining roster construction looks like
- What other teams can afford

### 2.2 Core Features

#### Feature 1: Draft Board State

Track the full state of the draft at all times:

- **Every team's roster and remaining budget**
  - When a player is won, record: player name, position, winning team, winning bid
  - Automatically calculate: remaining budget, remaining roster spots, max possible bid (budget - remaining_spots + 1)
- **Remaining player pool**
  - Starts with the full player value list from Part 1
  - As players are drafted, remove them from the pool and recalculate

#### Feature 2: Live Inflation/Deflation Calculator

This is the single most important feature. As the draft progresses, the relationship between remaining money and remaining talent shifts.

```
inflation_rate = (remaining_money_in_league / remaining_dollar_value_of_undrafted_players) - 1

adjusted_value = player_base_value × (1 + inflation_rate)
```

**Example**: If remaining money is $1,500 but the remaining player pool's base values sum to $1,200, inflation is 25%. A player valued at $20 is now "worth" $25 in this market.

Display this prominently. Update after every pick.

#### Feature 3: Bid Recommendation

When a player is nominated, show:
- **Base value** (from Part 1)
- **Inflation-adjusted value** (the "true" current value)
- **Recommended max bid** (adjusted value minus a small margin for discipline)
- **Color-coded signal**: GREEN (bargain — bid is below adjusted value), YELLOW (fair price), RED (overpay — bid exceeds adjusted value)

#### Feature 4: Nomination Strategy Advisor

Suggest which player to nominate based on:
- **Early draft**: Nominate elite players at positions you are NOT targeting to drain budgets. Nominate hype players who will go for more than they're worth.
- **Mid draft**: Nominate players you want, timed for when key rival teams are running low on budget.
- **Late draft**: Nominate your sleeper targets when competition is minimal.

Logic:
```
nomination_score = f(
  how_much_you_DON'T_want_the_player,
  how_much_they'll_overpay_relative_to_value,
  how_many_teams_still_need_that_position
)
```

Also track: "Players I want" — a personal watchlist. The overlay should tell you when to pivot from nominating decoys to nominating your targets.

#### Feature 5: Opponent Intelligence

For each team, show:
- Remaining budget
- Remaining roster needs (unfilled starting positions)
- Max bid they can place
- Positions they're likely targeting (based on what they haven't filled)
- **Threat level**: Which teams are most likely to compete with you for the players on your watchlist

#### Feature 6: Roster Optimizer

Given your remaining budget and unfilled positions, show:
- Best possible remaining roster (greedily allocate remaining budget across best available players at needed positions)
- "What if" scenario: If you spend $X on this player, what does your optimal remaining team look like?

### 2.3 User Interface Requirements

#### Layout

The overlay should be a **single-page web app** with a dashboard layout. Four main panels:

1. **Top Bar**: League state summary — current inflation rate, your remaining budget, your roster completeness, draft progress (e.g., "Pick 47 of 180")

2. **Left Panel — Player Board**: Scrollable, searchable, filterable list of all remaining players with columns for: Rank, Name, Pos, Base Value, Adjusted Value, Tier. Click a player to see detail view. Filter by position. Sort by any column. Search by name.

3. **Center Panel — Active Auction**: The player currently being auctioned. Large display showing: player name/pos/team, your valuation, bid guidance (green/yellow/red), and a "Mark as Won" button (enter winning team + price).

4. **Right Panel — Draft Log + Teams**: Tabbed view. Tab 1 = chronological draft log. Tab 2 = team-by-team roster/budget view. Tab 3 = your roster + nomination advisor.

#### Interaction Model

- **Recording picks**: User manually enters each winning bid (player, team, price). The overlay updates everything reactively.
  - Include autocomplete on player names
  - Include a quick "I won this player" button that auto-fills your team
- **Nomination**: When it's your turn to nominate, the overlay highlights its top suggestion with reasoning
- **Watchlist**: User can star/flag players pre-draft. Overlay tracks and alerts when watchlist players are nominated.

#### Visual Design

- Dark mode by default (long drafts are tiring on the eyes)
- High contrast for the bid guidance colors
- Large, readable typography for the active auction panel (needs to be glanceable during fast bidding)
- Responsive — should work on a laptop screen alongside whatever platform the draft is happening on (ESPN, Yahoo, Sleeper, etc.)
- Subtle animations for state changes (new pick recorded, inflation update, etc.)

### 2.4 Technology

- **React single-page app** (single .jsx file for portability)
- All state held in-memory (React state / useReducer)
- Imports the player values JSON from Part 1 (can be pasted or loaded)
- No backend required — everything runs client-side
- Should be usable by opening a single HTML/JSX file

### 2.5 Data Flow

```
[Part 1: Analytics Engine]
        |
        | outputs: players.json
        |   (name, team, pos, projPts, VOR, dollarValue, tier, riskFlag)
        |
        v
[Part 2: Live Draft Overlay]
        |
        | loads players.json at draft start
        | user records picks in real time
        |
        v
[Reactive State Engine]
        |
        ├── recalculates inflation after every pick
        ├── updates opponent budgets and rosters
        ├── regenerates nomination suggestions
        └── re-optimizes your remaining roster plan
```

---

## Part 3: Strategic Logic (Encode This Into Both Tools)

### 3.1 Stars and Scrubs vs. Balanced Strategy

The engine should help the user decide between two macro strategies:

- **Stars and Scrubs**: Spend 65-75% of budget on 3-4 elite players. Fill remaining roster at $1-3. Works because elite players have disproportionate value and $1-3 dart throws hit at similar rates to $8-12 "safe" picks.
- **Balanced**: Spread budget more evenly, targeting mid-tier value. Lower ceiling, higher floor.

The overlay should model both approaches pre-draft and show the projected starting lineup under each strategy so the user can choose.

### 3.2 Positional Spending Targets

Based on the valuation model, provide recommended budget allocation by position. Example for a 12-team PPR league with $200 budget:

```
QB:   $5-15  (don't overpay — QB is deep)
RB1:  $45-60 (elite RBs are scarce)
RB2:  $20-35
WR1:  $40-55
WR2:  $20-35
TE:   $5-40  (bimodal: elite TE or punt)
FLEX: $10-25
K:    $1
DST:  $1
BENCH: $1 each
```

These ranges should be auto-generated from the valuation model, not hard-coded.

### 3.3 Nomination Strategy Logic

Encode these rules for the nomination advisor:

**Phase 1 — First 25% of draft (burn other budgets):**
- Nominate the most hyped player at a position you are NOT targeting
- Prefer players with large gaps between public ADP value and your model's value (overhyped players)
- Nominate elite QBs early if you plan to punt QB — someone will overpay

**Phase 2 — Middle 50% of draft (strategic targeting):**
- Begin nominating players on your watchlist
- Time nominations for when your biggest competitors at that position are budget-constrained
- If a position run is happening (e.g., everyone is buying WRs), nominate a player at a different position to get value while demand is elsewhere

**Phase 3 — Final 25% of draft (value hunting):**
- Nominate your sleeper targets
- Nominate players others have forgotten about
- If you have excess budget, bid up opponents' targets to drain their remaining funds

### 3.4 In-Draft Decision Rules

Encode these as real-time alerts in the overlay:

- **"Drop everything" alert**: A player in Tier 1 at any position is going for less than 70% of inflation-adjusted value → bid aggressively regardless of your plan
- **"Let it go" alert**: A player's current bid has exceeded 120% of inflation-adjusted value → stop bidding, there will be equivalent value later
- **Position run warning**: 3+ players at the same position drafted in a row → expect a brief dip in prices at that position as the buying frenzy fades, prepare to buy
- **Budget alert**: Your max bid is approaching your top remaining target's adjusted value → you need to act soon or you'll be priced out
- **Endgame mode**: When you have only bench spots left, switch all recommendations to $1 targets with the highest upside (VOR per dollar)

---

## Part 4: Implementation Notes for the Builder

### 4.1 What to Build First

1. **Analytics engine** (Part 1) — This is the foundation. Get the valuation model working end-to-end with sample data before touching the UI.
2. **Draft overlay** (Part 2) — Once values are solid, build the overlay. Start with the core draft log + inflation calculator, then layer on nomination strategy and opponent tracking.

### 4.2 Sample / Mock Data

Since the NFL season may not have started yet and projections may not be available, the builder should:
- Include a sample projections CSV with realistic mock data for testing (50-80 players across all positions)
- OR use prior-year projections as a development dataset
- The system should work with ANY projection file that matches the expected schema

### 4.3 Key Edge Cases to Handle

- **Tied VOR**: When multiple players have identical VOR, break ties by ADP (lower ADP = drafted earlier = ranked higher)
- **Zero or negative VOR**: All such players get $1 minimum value
- **Budget math rounding**: Dollar values will not sum perfectly to the league total after rounding. Distribute the rounding remainder to the highest-valued players ($1 each, top-down)
- **FLEX position modeling**: FLEX spots go to the highest-VOR player among eligible positions after starters are filled. The replacement level for FLEX-eligible positions should account for this.
- **Player goes undrafted**: If a player in the pool is never nominated and the draft ends, they shouldn't break the state. Handle gracefully.
- **Trades during draft**: Some leagues allow budget trading. Include an optional "adjust team budget" function.

### 4.4 Validation

Before considering the build complete, verify:
- Total dollar values across all players ≈ total league money (within rounding tolerance)
- No player is valued below $1
- Replacement-level players are valued at exactly $1
- Inflation rate starts at 0% and fluctuates realistically as the draft progresses (typically inflates early as elite players go for premium, then may deflate or re-inflate late)
- The nomination advisor doesn't recommend players already drafted
- Opponent max-bid calculations are always accurate: max_bid = remaining_budget - remaining_roster_spots + 1

### 4.5 Stretch Goals (Nice to Have)

- **Draft history replay**: Import a completed draft log and replay it with the engine's recommendations to see what you "should" have done — useful for post-season analysis
- **Monte Carlo simulation**: Before the draft, simulate 1,000 drafts with randomized opponent behavior to identify which players you're most likely to get at value
- **Multi-format export**: Export your final cheat sheet as a printable PDF with tier-based coloring
- **Voice/quick entry**: Allow entering picks via keyboard shortcuts (e.g., type "mahomes kc 42" to record Patrick Mahomes going to Kansas City's manager for $42)

---

## Appendix A: Glossary

| Term | Definition |
|------|-----------|
| VOR | Value Over Replacement — the fantasy point gap between a player and the best freely available player at their position |
| Replacement Level | The point threshold below which a player can be found on waivers for free |
| Inflation Rate | The ratio of remaining league money to remaining player value, expressed as a percentage above/below 1.0 |
| ADP | Average Draft Position — where a player is typically selected across public drafts |
| Tier | A cluster of players with statistically similar projected value; players within a tier are roughly interchangeable |
| Stars and Scrubs | Auction strategy of concentrating budget on a few elite players and filling the rest at minimum price |
| Nomination | In an auction draft, each team takes turns choosing which player to put up for bidding |

## Appendix B: Expected File Schema

### projections.csv (Input to Part 1)

```csv
name,team,pos,pass_yds,pass_tds,ints,rush_yds,rush_tds,receptions,rec_yds,rec_tds,fumbles_lost
Patrick Mahomes,KC,QB,4800,38,10,350,2,0,0,0,1
Saquon Barkley,PHI,RB,0,0,0,1400,12,55,420,3,2
...
```

### league_settings.json (Input to Part 1)

See Section 1.3 for full schema.

### players.json (Output of Part 1, Input to Part 2)

```json
{
  "meta": {
    "league_name": "Work League 2026",
    "num_teams": 12,
    "budget": 200,
    "scoring_format": "PPR",
    "generated_at": "2026-08-15T10:00:00Z"
  },
  "players": [
    {
      "id": "patrick-mahomes",
      "name": "Patrick Mahomes",
      "team": "KC",
      "position": "QB",
      "projected_points": 385.2,
      "vor": 72.1,
      "base_dollar_value": 18,
      "tier": 1,
      "position_rank": 1,
      "risk_flags": [],
      "notes": ""
    }
  ]
}
```

---

*End of spec. This document contains everything needed to build both the analytics engine and the live draft overlay. Start with Part 1, validate the model, then build Part 2 on top of it.*