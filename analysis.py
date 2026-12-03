"""Stockfish score helpers and move-by-move game analysis.

The engine's top principal-variation move is treated as the reference move.
Move labels are independent app heuristics, not Chess.com proprietary values.
"""
import chess
import chess.engine
from game_statistics import classify


def score_to_cp(pov_score, color=chess.WHITE):
    """Return a centipawn score from ``color``'s point of view."""
    return pov_score.pov(color).score(mate_score=100000)


def _expected_score(pov_score, color, ply):
    """Expected game score (0..1) using Stockfish's WDL model.

    Falls back to a bounded logistic conversion for older python-chess builds.
    """
    try:
        wdl = pov_score.wdl(pov=color, model="sf", ply=ply)
        return float(wdl.expectation())
    except (AttributeError, TypeError, ValueError):
        cp = score_to_cp(pov_score, color)
        if abs(cp) >= 100000:
            return 1.0 if cp > 0 else 0.0
        # Smooth fallback; deliberately less steep than raw centipawn scoring.
        import math
        return 1.0 / (1.0 + math.exp(-cp / 400.0))


def analyze_position_sequence(engine, start_board, moves, depth=12):
    """Analyze each played move against Stockfish's best move.

    Existing UI fields (ply, san, side, best, best_uci, loss,
    classification, evaluation) are preserved. Additional fields expose
    win-chance loss and whether the played move exactly matches the engine PV.
    """
    board = start_board.copy()
    initial = engine.analyse(board, chess.engine.Limit(depth=depth))
    evaluations = [score_to_cp(initial["score"]) / 100.0]
    rows = []

    for ply, move in enumerate(moves, start=1):
        if move not in board.legal_moves:
            break

        mover = board.turn
        before = engine.analyse(board, chess.engine.Limit(depth=depth))
        before_score = before["score"]
        before_cp = score_to_cp(before_score, mover)
        best_move = before.get("pv", [None])[0]
        san = board.san(move)
        best_san = board.san(best_move) if best_move else "—"
        is_best = best_move == move

        board.push(move)
        after = engine.analyse(board, chess.engine.Limit(depth=depth))
        after_score = after["score"]
        after_cp = score_to_cp(after_score, mover)

        # Never allow a negative loss from engine search noise.
        loss = max(0, int(round(before_cp - after_cp)))
        before_expected = _expected_score(before_score, mover, ply)
        after_expected = _expected_score(after_score, mover, ply)
        win_chance_loss = max(0.0, before_expected - after_expected)

        # Exact top engine move is always Best. A near-equal alternative is
        # Excellent rather than incorrectly being called Best.
        classification = "Best" if is_best else classify(loss)
        white_eval = score_to_cp(after_score) / 100.0
        evaluations.append(white_eval)
        rows.append({
            "ply": ply,
            "san": san,
            "side": "White" if mover == chess.WHITE else "Black",
            "best": best_san,
            "best_uci": best_move.uci() if best_move else None,
            "loss": loss,
            "classification": classification,
            "evaluation": white_eval,
            "is_best": is_best,
            "win_chance_loss": win_chance_loss,
        })

    final = engine.analyse(board, chess.engine.Limit(depth=max(depth, 12)))
    pv = final.get("pv", [None])[0]
    return {
        "rows": rows,
        "evaluations": evaluations,
        "best_move": board.san(pv) if pv else "—",
        "final_eval": score_to_cp(final["score"]) / 100.0,
    }
