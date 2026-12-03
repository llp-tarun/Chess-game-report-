"""Move classification and outcome-aware aggregate game statistics."""
import math

CLASSES = ("Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder")


def classify(loss_cp):
    """Classify a non-best move by centipawn loss.

    These transparent thresholds are Chess Review Lab heuristics, not
    Chess.com thresholds. The exact engine top move is marked Best by analysis.py.
    """
    loss = max(0.0, float(loss_cp))
    if loss <= 10:
        return "Excellent"
    if loss <= 30:
        return "Good"
    if loss <= 70:
        return "Inaccuracy"
    if loss <= 150:
        return "Mistake"
    return "Blunder"


def calculate_accuracy(rows):
    """Estimate per-side accuracy from Stockfish expected-score loss.

    Each move is weighted by the change in expected game score (WDL), making
    the estimate more position-sensitive than averaging centipawn loss.
    Older rows without WDL loss retain a bounded centipawn fallback.
    """
    scores = {"White": [], "Black": []}
    for row in rows:
        side = row.get("side")
        if side not in scores:
            continue
        if "win_chance_loss" in row:
            loss = max(0.0, min(1.0, float(row["win_chance_loss"])))
            move_score = 100.0 * math.exp(-4.0 * loss)
        else:
            cp_loss = max(0.0, float(row.get("loss", 0)))
            move_score = 100.0 * math.exp(-cp_loss / 100.0)
        scores[side].append(move_score)

    return {
        side: (round(sum(values) / len(values), 1) if values else None)
        for side, values in scores.items()
    }


def summarize(rows):
    counts = {
        "White": {name: 0 for name in CLASSES},
        "Black": {name: 0 for name in CLASSES},
    }

    side_totals = {"White": [], "Black": []}

    for row in rows:
        kind = row.get("classification", "Unknown")
        side = row.get("side")

        if side in counts and kind in counts[side]:
            counts[side][kind] += 1

        if side in side_totals:
            side_totals[side].append(float(row.get("loss", 0)))

    averages = {
        side: (sum(values) / len(values) if values else 0.0)
        for side, values in side_totals.items()
    }

    return {
        "counts": counts,
        "averages": averages,
        "total_plies": len(rows),
    }