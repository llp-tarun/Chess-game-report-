"""Stockfish score helpers and per-move UCI analysis."""
import chess
import chess.engine
from game_statistics import classify

def score_to_cp(pov_score, color=chess.WHITE):
    return pov_score.pov(color).score(mate_score=100000)

def analyze_position_sequence(engine, start_board, moves, depth=10):
    board = start_board.copy()
    initial = engine.analyse(board, chess.engine.Limit(depth=depth))
    evaluations = [score_to_cp(initial["score"]) / 100.0]
    rows = []
    for ply, move in enumerate(moves, start=1):
        if move not in board.legal_moves: break
        mover = board.turn
        before = engine.analyse(board, chess.engine.Limit(depth=depth))
        before_cp = score_to_cp(before["score"], mover)
        san = board.san(move)
        best_move = before.get("pv", [None])[0]
        best_san = board.san(best_move) if best_move else "—"
        board.push(move)
        after = engine.analyse(board, chess.engine.Limit(depth=depth))
        after_cp = score_to_cp(after["score"], mover)
        loss = max(0, before_cp-after_cp)
        white_eval = score_to_cp(after["score"]) / 100.0
        evaluations.append(white_eval)
        rows.append({"ply":ply,"san":san,"side":"White" if mover else "Black","best":best_san,"best_uci": best_move.uci() if best_move else None,"loss":loss,"classification":classify(loss),"evaluation":white_eval})
    final = engine.analyse(board, chess.engine.Limit(depth=12))
    pv = final.get("pv", [None])[0]
    return {"rows":rows,"evaluations":evaluations,"best_move":board.san(pv) if pv else "—","final_eval":score_to_cp(final["score"])/100.0}
