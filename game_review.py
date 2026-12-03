"""PGN helpers and move-review report formatting."""
import io
import chess
import chess.pgn

def parse_pgn(text):
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None:
        raise ValueError("No valid PGN game found")
    start = game.board()
    moves = list(game.mainline_moves())
    board = start.copy()
    for move in moves:
        if move not in board.legal_moves:
            raise ValueError(f"Illegal PGN move: {move.uci()}")
        board.push(move)
    return start, moves

def build_pgn(start_board, moves):
    game = chess.pgn.Game()
    game.headers["Event"] = "Chess Review Lab"
    if start_board.fen() != chess.STARTING_FEN:
        game.setup(start_board)
    node = game
    board = start_board.copy()
    for move in moves:
        if move not in board.legal_moves:
            break
        node = node.add_variation(move)
        board.push(move)
    return game

def format_move_report(rows):
    lines = ["MOVE-BY-MOVE REVIEW", "Ply  Side   Played   Best move   CPL   Class   Eval"]
    for row in rows:
        lines.append(f"{row['ply']:>3}  {row['side']:<5}  {row['san']:<7}  {row['best']:<8}  {row['loss']:>4}  {row['classification']:<10}  {row['evaluation']:+.2f}")
    lines.append("\nBest = exact Stockfish top move. Other labels use CPL bands; accuracy uses Stockfish WDL expected-score loss when available. These are Chess Review Lab estimates, not Chess.com metrics.")
    return "\n".join(lines)
