"""Move classification and aggregate game statistics."""

import math

def calculate_accuracy(rows):
    losses = {"White": [], "Black": []}

    for row in rows:
        side = row["side"]
        loss = max(0, float(row["loss"]))
        losses[side].append(loss)

    accuracy = {}

    for side, values in losses.items():
        if not values:
            accuracy[side] = None
            continue

        # Exponential penalty for centipawn loss.
        scores = [100 * math.exp(-loss / 100) for loss in values]
        accuracy[side] = round(sum(scores) / len(scores), 1)

    return accuracy


CLASSES = ("Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder")

def classify(loss_cp):
    if loss_cp <= 10: return "Best"
    if loss_cp <= 25: return "Excellent"
    if loss_cp <= 50: return "Good"
    if loss_cp <= 100: return "Inaccuracy"
    if loss_cp <= 200: return "Mistake"
    return "Blunder"

def summarize(rows):
    counts = {name: 0 for name in CLASSES}
    side_totals = {"White": [], "Black": []}
    for row in rows:
        counts[row["classification"]] += 1
        side_totals[row["side"]].append(row["loss"])
    averages = {side: (sum(vals)/len(vals) if vals else 0.0) for side, vals in side_totals.items()}
    return {"counts": counts, "averages": averages, "total_plies": len(rows)}
