#!/usr/bin/env python3
"""
Fantasy Football Pre-Draft Analytics Engine

Ingests player projections and league settings, outputs dollar valuations
using Value Over Replacement (VOR) methodology.

Usage:
    python generate_values.py --projections projections.csv --settings league_settings.json --output values.json
"""

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone

import numpy as np
from sklearn.cluster import KMeans


def load_projections(filepath):
    """Load player projections from CSV."""
    players = []
    with open(filepath, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            player = {
                "name": row["name"].strip(),
                "team": row["team"].strip(),
                "pos": row["pos"].strip().upper(),
                "pass_yds": float(row.get("pass_yds", 0) or 0),
                "pass_tds": float(row.get("pass_tds", 0) or 0),
                "ints": float(row.get("ints", 0) or 0),
                "rush_yds": float(row.get("rush_yds", 0) or 0),
                "rush_tds": float(row.get("rush_tds", 0) or 0),
                "receptions": float(row.get("receptions", 0) or 0),
                "rec_yds": float(row.get("rec_yds", 0) or 0),
                "rec_tds": float(row.get("rec_tds", 0) or 0),
                "fumbles_lost": float(row.get("fumbles_lost", 0) or 0),
                "proj_pts_override": row.get("proj_pts_override", "").strip(),
            }
            players.append(player)
    return players


def load_settings(filepath):
    """Load league settings from JSON."""
    with open(filepath) as f:
        return json.load(f)


def calculate_fantasy_points(player, scoring):
    if player["proj_pts_override"]:
        return float(player["proj_pts_override"])

    pts = 0.0
    pts += player["pass_yds"] * scoring.get("pass_yard", 0.04)
    pts += player["pass_tds"] * scoring.get("pass_td", 4)
    pts += player["ints"] * scoring.get("interception", -2)
    pts += player["rush_yds"] * scoring.get("rush_yard", 0.1)
    pts += player["rush_tds"] * scoring.get("rush_td", 6)
    pts += player["receptions"] * scoring.get("reception", 1.0)
    pts += player["rec_yds"] * scoring.get("rec_yard", 0.1)
    pts += player["rec_tds"] * scoring.get("rec_td", 6)
    pts += player["fumbles_lost"] * scoring.get("fumble_lost", -2)
    return round(pts, 1)


def determine_replacement_levels(players_by_pos, settings):
    num_teams = settings["num_teams"]
    roster = settings["roster"]
    flex_positions = settings.get("flex_positions", ["RB", "WR", "TE"])
    overrides = settings.get("replacement_overrides", {})

    replacement_ranks = {}

    qb_slots = roster.get("QB", 1)
    replacement_ranks["QB"] = int(round(qb_slots * num_teams * 1.2))

    flex_slots = roster.get("FLEX", 1)
    flex_share = {}
    for pos in flex_positions:
        if pos in ("RB", "WR"):
            flex_share[pos] = flex_slots * 0.4
        else:
            flex_share[pos] = flex_slots * 0.2

    rb_slots = roster.get("RB", 2)
    replacement_ranks["RB"] = int(round((rb_slots + flex_share.get("RB", 0)) * num_teams * 1.3))

    wr_slots = roster.get("WR", 2)
    replacement_ranks["WR"] = int(round((wr_slots + flex_share.get("WR", 0)) * num_teams * 1.3))

    te_slots = roster.get("TE", 1)
    replacement_ranks["TE"] = int(round((te_slots + flex_share.get("TE", 0)) * num_teams * 1.2))

    k_slots = roster.get("K", 1)
    replacement_ranks["K"] = k_slots * num_teams

    dst_slots = roster.get("DST", 1)
    replacement_ranks["DST"] = dst_slots * num_teams

    for pos, rank in overrides.items():
        replacement_ranks[pos] = rank

    replacement_points = {}
    for pos, rank in replacement_ranks.items():
        pos_players = sorted(players_by_pos.get(pos, []), key=lambda p: p["fantasy_points"], reverse=True)
        if rank <= len(pos_players):
            replacement_points[pos] = pos_players[rank - 1]["fantasy_points"]
        elif pos_players:
            replacement_points[pos] = pos_players[-1]["fantasy_points"]
        else:
            replacement_points[pos] = 0.0

    return replacement_points, replacement_ranks


def calculate_vor(players, replacement_points):
    for player in players:
        repl = replacement_points.get(player["pos"], 0)
        player["vor"] = round(player["fantasy_points"] - repl, 1)


def convert_vor_to_dollars(players, settings):
    num_teams = settings["num_teams"]
    budget = settings["auction_budget"]
    roster = settings["roster"]
    bench_spots = roster.get("BENCH", 6)

    total_money = num_teams * budget
    money_for_starters = total_money - (num_teams * bench_spots * 1)

    positive_vor_sum = sum(p["vor"] for p in players if p["vor"] > 0)

    if positive_vor_sum <= 0:
        for p in players:
            p["dollar_value"] = 1
        return

    for p in players:
        if p["vor"] > 0:
            p["dollar_value"] = (p["vor"] / positive_vor_sum) * money_for_starters
        else:
            p["dollar_value"] = 1

    for p in players:
        p["dollar_value"] = max(1, round(p["dollar_value"]))

    # Fix rounding remainder
    current_total = sum(p["dollar_value"] for p in players)
    target_total = total_money
    remainder = target_total - current_total

    sorted_by_value = sorted(players, key=lambda p: p["vor"], reverse=True)
    i = 0
    while remainder > 0 and i < len(sorted_by_value):
        sorted_by_value[i]["dollar_value"] += 1
        remainder -= 1
        i += 1
    while remainder < 0:
        for p in reversed(sorted_by_value):
            if p["dollar_value"] > 1 and remainder < 0:
                p["dollar_value"] -= 1
                remainder += 1
            if remainder >= 0:
                break


def apply_scarcity_premium(players):
    pos_counts = {}
    for p in players:
        if p["vor"] > 0:
            pos_counts[p["pos"]] = pos_counts.get(p["pos"], 0) + 1

    scarcity_multipliers = {}
    for pos, count in pos_counts.items():
        if count <= 6:
            scarcity_multipliers[pos] = 1.15
        elif count <= 12:
            scarcity_multipliers[pos] = 1.10
        elif count <= 18:
            scarcity_multipliers[pos] = 1.05
        else:
            scarcity_multipliers[pos] = 1.0

    for p in players:
        mult = scarcity_multipliers.get(p["pos"], 1.0)
        if mult > 1.0 and p["vor"] > 0:
            p["dollar_value"] = max(1, round(p["dollar_value"] * mult))


def renormalize_dollars(players, settings):
    """Re-normalize dollar values to match total league money after adjustments."""
    num_teams = settings["num_teams"]
    budget = settings["auction_budget"]
    total_money = num_teams * budget

    repl_count = sum(1 for p in players if p["vor"] <= 0)
    repl_money = repl_count * 1
    target_for_valued = total_money - repl_money

    valued = [p for p in players if p["vor"] > 0]
    current_valued_total = sum(p["dollar_value"] for p in valued)

    if current_valued_total <= 0:
        return

    scale = target_for_valued / current_valued_total
    for p in valued:
        p["dollar_value"] = max(1, round(p["dollar_value"] * scale))

    # Fix any remaining rounding gap
    current_total = sum(p["dollar_value"] for p in players)
    remainder = total_money - current_total

    sorted_by_value = sorted(valued, key=lambda p: p["vor"], reverse=True)
    i = 0
    while remainder > 0 and i < len(sorted_by_value):
        sorted_by_value[i]["dollar_value"] += 1
        remainder -= 1
        i += 1
    while remainder < 0:
        for p in reversed(sorted_by_value):
            if p["dollar_value"] > 1 and remainder < 0:
                p["dollar_value"] -= 1
                remainder += 1
            if remainder >= 0:
                break


def assign_tiers(players):
    positions = set(p["pos"] for p in players)

    for pos in positions:
        pos_players = [p for p in players if p["pos"] == pos and p["vor"] > 0]
        if len(pos_players) < 2:
            for p in pos_players:
                p["tier"] = 1
            continue

        vors = np.array([p["vor"] for p in pos_players]).reshape(-1, 1)

        n_tiers = max(2, min(5, int(math.sqrt(len(pos_players)))))
        n_tiers = min(n_tiers, len(pos_players))

        kmeans = KMeans(n_clusters=n_tiers, random_state=42, n_init=10)
        labels = kmeans.fit_predict(vors)

        cluster_means = {}
        for label in set(labels):
            cluster_means[label] = np.mean(vors[labels == label])

        sorted_clusters = sorted(cluster_means.keys(), key=lambda l: cluster_means[l], reverse=True)
        label_to_tier = {label: tier + 1 for tier, label in enumerate(sorted_clusters)}

        for i, p in enumerate(pos_players):
            p["tier"] = label_to_tier[labels[i]]

    for p in players:
        if p["vor"] <= 0:
            p["tier"] = 99


def assign_position_ranks(players):
    positions = set(p["pos"] for p in players)
    for pos in positions:
        pos_players = sorted(
            [p for p in players if p["pos"] == pos],
            key=lambda p: (-p["vor"], -p["fantasy_points"]),
        )
        for rank, p in enumerate(pos_players, 1):
            p["position_rank"] = rank


def generate_id(name):
    return name.lower().replace(" ", "-").replace(".", "").replace("'", "")


def build_cheat_sheet(players, replacement_points):
    sheet = {"top_targets_by_position": {}, "sleepers": [], "position_summaries": {}}

    positions = ["QB", "RB", "WR", "TE", "K", "DST"]
    for pos in positions:
        pos_players = sorted(
            [p for p in players if p["pos"] == pos],
            key=lambda p: -p["vor"],
        )
        sheet["top_targets_by_position"][pos] = [
            {"name": p["name"], "team": p["team"], "dollar_value": p["dollar_value"], "tier": p["tier"]}
            for p in pos_players[:5]
        ]

        valued_players = [p for p in pos_players if p["vor"] > 0]
        if valued_players:
            sheet["position_summaries"][pos] = {
                "players_with_value": len(valued_players),
                "replacement_level_pts": round(replacement_points.get(pos, 0), 1),
                "top_value": valued_players[0]["dollar_value"] if valued_players else 0,
                "median_value": valued_players[len(valued_players) // 2]["dollar_value"] if valued_players else 0,
            }

    valued = [p for p in players if p["dollar_value"] > 1 and p["vor"] > 0]
    for p in valued:
        p["vor_per_dollar"] = round(p["vor"] / p["dollar_value"], 2)
    sleeper_candidates = sorted(valued, key=lambda p: -p["vor_per_dollar"])
    sheet["sleepers"] = [
        {
            "name": p["name"],
            "pos": p["pos"],
            "team": p["team"],
            "dollar_value": p["dollar_value"],
            "vor_per_dollar": p["vor_per_dollar"],
        }
        for p in sleeper_candidates[:10]
    ]

    return sheet


def print_value_board(players):
    sorted_players = sorted(players, key=lambda p: (-p["vor"], -p["fantasy_points"]))

    header = f"{'Rank':<5} {'Player':<28} {'Team':<5} {'Pos':<5} {'Proj Pts':<10} {'VOR':<8} {'$Value':<8} {'Tier':<5} {'PosRk':<6}"
    print("\n" + "=" * len(header))
    print("FANTASY FOOTBALL AUCTION VALUE BOARD")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    for rank, p in enumerate(sorted_players, 1):
        tier_str = str(p["tier"]) if p["tier"] < 99 else "REPL"
        print(
            f"{rank:<5} {p['name']:<28} {p['team']:<5} {p['pos']:<5} "
            f"{p['fantasy_points']:<10.1f} {p['vor']:<8.1f} ${p['dollar_value']:<7} "
            f"{tier_str:<5} {p['pos']}{p['position_rank']}"
        )

    print()


def print_position_boards(players):
    positions = ["QB", "RB", "WR", "TE", "K", "DST"]
    for pos in positions:
        pos_players = sorted(
            [p for p in players if p["pos"] == pos],
            key=lambda p: (-p["vor"], -p["fantasy_points"]),
        )
        print(f"\n--- {pos} Rankings ---")
        print(f"{'Rk':<4} {'Player':<28} {'Team':<5} {'Pts':<10} {'VOR':<8} {'$':<6} {'Tier':<5}")
        for p in pos_players:
            tier_str = str(p["tier"]) if p["tier"] < 99 else "REPL"
            print(
                f"{p['position_rank']:<4} {p['name']:<28} {p['team']:<5} "
                f"{p['fantasy_points']:<10.1f} {p['vor']:<8.1f} ${p['dollar_value']:<5} {tier_str}"
            )


def print_cheat_sheet(sheet):
    print("\n" + "=" * 60)
    print("CHEAT SHEET SUMMARY")
    print("=" * 60)

    print("\n--- Top Targets by Position ---")
    for pos, targets in sheet["top_targets_by_position"].items():
        print(f"\n  {pos}:")
        for t in targets:
            print(f"    {t['name']} ({t['team']}) - ${t['dollar_value']} [Tier {t['tier']}]")

    print("\n--- Sleepers (Best VOR per Dollar) ---")
    for s in sheet["sleepers"]:
        print(f"  {s['name']} ({s['pos']}, {s['team']}) - ${s['dollar_value']} ({s['vor_per_dollar']} VOR/$)")

    print("\n--- Position Depth ---")
    for pos, summary in sheet["position_summaries"].items():
        print(
            f"  {pos}: {summary['players_with_value']} players with value | "
            f"Repl: {summary['replacement_level_pts']} pts | "
            f"Top: ${summary['top_value']} | Median: ${summary['median_value']}"
        )
    print()


def build_output_json(players, settings, replacement_points, replacement_ranks, cheat_sheet):
    sorted_players = sorted(players, key=lambda p: (-p["vor"], -p["fantasy_points"]))

    scoring_format = "PPR" if settings["scoring"].get("reception", 0) >= 1.0 else (
        "Half PPR" if settings["scoring"].get("reception", 0) >= 0.5 else "Standard"
    )

    output = {
        "meta": {
            "league_name": settings.get("league_name", "Fantasy League"),
            "num_teams": settings["num_teams"],
            "budget": settings["auction_budget"],
            "scoring_format": scoring_format,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "roster": settings["roster"],
            "flex_positions": settings.get("flex_positions", ["RB", "WR", "TE"]),
            "replacement_levels": {pos: {"rank": replacement_ranks[pos], "points": round(pts, 1)}
                                   for pos, pts in replacement_points.items()},
        },
        "players": [
            {
                "id": generate_id(p["name"]),
                "name": p["name"],
                "team": p["team"],
                "position": p["pos"],
                "projected_points": p["fantasy_points"],
                "vor": p["vor"],
                "base_dollar_value": p["dollar_value"],
                "tier": p["tier"] if p["tier"] < 99 else None,
                "position_rank": p["position_rank"],
                "risk_flags": p.get("risk_flags", []),
                "notes": "",
            }
            for p in sorted_players
        ],
        "cheat_sheet": cheat_sheet,
    }

    return output


def write_csv_output(players, filepath):
    sorted_players = sorted(players, key=lambda p: (-p["vor"], -p["fantasy_points"]))
    csv_path = filepath.replace(".json", ".csv") if filepath.endswith(".json") else filepath + ".csv"

    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Rank", "Player", "Team", "Pos", "Proj Pts", "VOR", "Dollar Value", "Tier", "Pos Rank", "Risk Flags"])
        for rank, p in enumerate(sorted_players, 1):
            tier_str = str(p["tier"]) if p["tier"] < 99 else "REPL"
            writer.writerow([
                rank,
                p["name"],
                p["team"],
                p["pos"],
                p["fantasy_points"],
                p["vor"],
                p["dollar_value"],
                tier_str,
                f"{p['pos']}{p['position_rank']}",
                "|".join(p.get("risk_flags", [])),
            ])

    print(f"CSV written to {csv_path}")


def validate(players, settings):
    num_teams = settings["num_teams"]
    budget = settings["auction_budget"]
    total_money = num_teams * budget

    total_values = sum(p["dollar_value"] for p in players)
    print(f"\n--- Validation ---")
    print(f"Total league money: ${total_money}")
    print(f"Total player values: ${total_values}")
    print(f"Difference: ${total_money - total_values}")

    min_val = min(p["dollar_value"] for p in players)
    print(f"Minimum player value: ${min_val} (should be >= $1)")

    repl_players = [p for p in players if p["vor"] <= 0]
    if repl_players:
        repl_vals = set(p["dollar_value"] for p in repl_players)
        print(f"Replacement-level player values: {repl_vals} (should all be $1)")

    assert min_val >= 1, "Found player valued below $1"
    assert abs(total_money - total_values) <= len(players), "Dollar values don't sum close to league total"
    print("All validations passed.\n")


def main():
    parser = argparse.ArgumentParser(description="Fantasy Football Pre-Draft Analytics Engine")
    parser.add_argument("--projections", default="projections.csv", help="Path to projections CSV")
    parser.add_argument("--settings", default="league_settings.json", help="Path to league settings JSON")
    parser.add_argument("--output", default="values.json", help="Output file path (JSON)")
    parser.add_argument("--quiet", action="store_true", help="Suppress console output")
    args = parser.parse_args()

    players = load_projections(args.projections)
    settings = load_settings(args.settings)

    # Step 1: Calculate fantasy points
    for p in players:
        p["fantasy_points"] = calculate_fantasy_points(p, settings["scoring"])
        p["risk_flags"] = []

    # Group by position
    players_by_pos = {}
    for p in players:
        players_by_pos.setdefault(p["pos"], []).append(p)

    # Step 2: Determine replacement levels
    replacement_points, replacement_ranks = determine_replacement_levels(players_by_pos, settings)

    # Step 3: Calculate VOR
    calculate_vor(players, replacement_points)

    # Step 4: Convert to dollars
    convert_vor_to_dollars(players, settings)

    # Step 5: Apply scarcity premium then re-normalize to league total
    apply_scarcity_premium(players)
    renormalize_dollars(players, settings)

    # Assign tiers and position ranks
    assign_tiers(players)
    assign_position_ranks(players)

    # Build cheat sheet
    cheat_sheet = build_cheat_sheet(players, replacement_points)

    if not args.quiet:
        print_value_board(players)
        print_position_boards(players)
        print_cheat_sheet(cheat_sheet)
        validate(players, settings)

    # Write JSON
    output = build_output_json(players, settings, replacement_points, replacement_ranks, cheat_sheet)
    with open(args.output, "w") as f:
        json.dump(output, f, indent=2)
    print(f"JSON written to {args.output}")

    # Write CSV
    write_csv_output(players, args.output)


if __name__ == "__main__":
    main()
