"""Chess Review Lab - KivyMD + python-chess.

The app includes a touch board, PGN import/export, move navigation,
Stockfish UCI analysis, a White-perspective evaluation graph, and statistics.
Stockfish is deliberately not bundled: an Android executable matching the
phone's ABI must be supplied separately.
"""
from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

import chess
import chess.pgn
import chess.engine

from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivymd.app import MDApp

BASE = Path(__file__).resolve().parent
PIECE_SHEET = BASE / "assets" / "pieces" / "pieces.png"

BG = (0.045, 0.060, 0.078, 1)
PANEL = (0.10, 0.13, 0.16, 1)
LIGHT = (0.91, 0.87, 0.77, 1)
DARK = (0.30, 0.46, 0.39, 1)
SELECTED = (0.91, 0.72, 0.24, 1)
TARGET = (0.48, 0.67, 0.42, 1)
LAST = (0.67, 0.66, 0.34, 1)
TEXT = (0.94, 0.95, 0.93, 1)
MUTED = (0.66, 0.71, 0.73, 1)
from kivy.uix.button import Button
from chess_review.chess_board import ChessBoard
from chess_review.evaluation_graph import EvaluationGraph
from analysis import analyze_position_sequence
from game_review import parse_pgn, build_pgn, format_move_report
from game_statistics import summarize

CLASSES = ("Best", "Excellent", "Good", "Inaccuracy", "Mistake", "Blunder")

def make_button(text, callback, height=42):
    button = Button(text=text, size_hint_y=None, height=dp(height), background_normal="", background_down="", background_color=(0.13,0.24,0.25,1), color=TEXT, font_size="13sp")
    button.bind(on_release=lambda *_: callback())
    return button

class ChessReviewApp(MDApp):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.start_board = chess.Board()
        self.board = self.start_board.copy()
        self.moves = []
        self.index = 0
        self.selected_square = None
        self.analysis_rows = []
        self.eval_history = [0.0]
        self.analysis_running = False
        self.engine_path = ""
        self.piece_sheet_texture = None
        self._piece_textures = {}

    def piece_texture(self, piece):
        key = (piece.color, piece.piece_type)
        if key in self._piece_textures:
            return self._piece_textures[key]
        if self.piece_sheet_texture is None:
            if not PIECE_SHEET.is_file():
                return None
            self.piece_sheet_texture = CoreImage(str(PIECE_SHEET)).texture
        col = {chess.KING: 0, chess.QUEEN: 1, chess.ROOK: 2,
               chess.BISHOP: 3, chess.KNIGHT: 4, chess.PAWN: 5}[piece.piece_type]
        # The white row is the top half of the source PNG; texture regions use
        # bottom-left coordinates, so white uses y=256 and black y=0.
        y = 256 if piece.color else 0
        self._piece_textures[key] = self.piece_sheet_texture.get_region(col * 256, y, 256, 256)
        return self._piece_textures[key]

    def build(self):
        self.title = "Chess Review Lab"
        self.theme_cls.theme_style = "Dark"
        self.theme_cls.primary_palette = "Teal"
        Window.clearcolor = BG

        scroll = ScrollView(do_scroll_x=False)
        root = GridLayout(cols=1, spacing=dp(7), padding=dp(9), size_hint_y=None)
        root.bind(minimum_height=root.setter("height"))
        scroll.add_widget(root)

        header = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        header.add_widget(Label(text="[b]♞ CHESS REVIEW LAB[/b]", markup=True,
                                color=TEXT, font_size="18sp"))
        header.add_widget(make_button("Import PGN", self.import_pgn, 40))
        root.add_widget(header)

        self.status_label = Label(text="White to move", size_hint_y=None,
                                  height=dp(28), color=MUTED, font_size="13sp")
        root.add_widget(self.status_label)

        board_holder = BoxLayout(size_hint=(1, None), height=min(Window.width - dp(18), dp(520)))
        self.board_widget = ChessBoard(self)
        board_holder.add_widget(self.board_widget)
        root.add_widget(board_holder)

        nav = GridLayout(cols=5, spacing=dp(4), size_hint_y=None, height=dp(42))
        for label, action in (("|◀", self.go_start), ("◀", self.previous_move),
                              ("▶", self.next_move), ("▶|", self.go_end),
                              ("↻", self.new_game)):
            nav.add_widget(make_button(label, action, 40))
        root.add_widget(nav)

        self.moves_label = Label(text="Moves: —", size_hint_y=None, height=dp(48),
                                 color=TEXT, font_size="12sp", halign="left", valign="middle")
        self.moves_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        root.add_widget(self.moves_label)

        self.analysis_label = Label(text="Import a PGN or play a game. Set a compatible Stockfish path to analyze.",
                                    size_hint_y=None, height=dp(44), color=MUTED,
                                    font_size="12sp", halign="left", valign="middle")
        self.analysis_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        root.add_widget(self.analysis_label)

        self.best_move_label = Label(text="Best move: —", size_hint_y=None,
                                     height=dp(28), color=TEXT, font_size="13sp")
        root.add_widget(self.best_move_label)
        root.add_widget(Label(text="EVALUATION · WHITE'S PERSPECTIVE", size_hint_y=None,
                              height=dp(22), color=MUTED, font_size="11sp"))
        self.graph = EvaluationGraph()
        root.add_widget(self.graph)

        self.stats_label = Label(text="Game statistics: not analyzed yet", size_hint_y=None,
                                 height=dp(60), color=MUTED, font_size="12sp",
                                 halign="left", valign="middle")
        self.stats_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        root.add_widget(self.stats_label)

        actions = GridLayout(cols=3, spacing=dp(5), size_hint_y=None, height=dp(88))
        for label, action in (("Analyze", self.analyze_game), ("Engine path", self.engine_dialog),
                              ("Move report", self.move_report), ("Copy PGN", self.copy_pgn),
                              ("Save PGN", self.save_pgn), ("Copy FEN", self.copy_fen)):
            actions.add_widget(make_button(label, action, 40))
        root.add_widget(actions)
        self.refresh()
        return scroll

    def refresh(self):
        if hasattr(self, "board_widget"):
            self.board_widget.refresh()
        if self.board.is_checkmate():
            status = "Checkmate"
        elif self.board.is_stalemate():
            status = "Draw by stalemate"
        elif self.board.is_check():
            status = ("White" if self.board.turn else "Black") + " is in check"
        elif self.board.is_game_over():
            status = "Game over · " + self.board.result()
        else:
            status = ("White" if self.board.turn else "Black") + " to move"
        self.status_label.text = f"{status}   ·   Ply {self.index}/{len(self.moves)}"
        temp = self.start_board.copy()
        san_items = []
        for move in self.moves[:self.index]:
            san = temp.san(move)
            if temp.turn:
                san_items.append(f"{temp.fullmove_number}. {san}")
            elif san_items:
                san_items[-1] += f" {san}"
            temp.push(move)
        self.moves_label.text = "   ".join(san_items[-8:]) if san_items else "Moves: —"

    def _rebuild_to_index(self, index):
        self.index = max(0, min(index, len(self.moves)))
        self.board = self.start_board.copy()
        for move in self.moves[:self.index]:
            if move not in self.board.legal_moves:
                break
            self.board.push(move)
        self.selected_square = None
        self.refresh()

    def tap_square(self, square):
        if self.board.is_game_over():
            self.notify("The game has ended. Start a new game to continue.")
            return
        if self.selected_square is None:
            piece = self.board.piece_at(square)
            if piece and piece.color == self.board.turn:
                self.selected_square = square
        elif square == self.selected_square:
            self.selected_square = None
        else:
            candidates = [m for m in self.board.legal_moves
                          if m.from_square == self.selected_square and m.to_square == square]
            if candidates:
                if candidates[0].promotion:
                    self.show_promotion(self.selected_square, square)
                    return
                self.commit_move(candidates[0])
                return
            piece = self.board.piece_at(square)
            self.selected_square = square if piece and piece.color == self.board.turn else None
        self.refresh()

    def commit_move(self, move):
        if move not in self.board.legal_moves:
            return
        self.moves = self.moves[:self.index]
        self.board.push(move)
        self.moves.append(move)
        self.index += 1
        self.clear_analysis()
        self.selected_square = None
        self.refresh()

    def show_promotion(self, from_sq, to_sq):
        content = GridLayout(cols=4, spacing=dp(5), padding=dp(8))
        popup = Popup(title="Promote pawn", content=content,
                      size_hint=(0.94, None), height=dp(120))
        for name, kind in (("Queen", chess.QUEEN), ("Rook", chess.ROOK),
                           ("Bishop", chess.BISHOP), ("Knight", chess.KNIGHT)):
            content.add_widget(make_button(name, lambda pt=kind: self._finish_promotion(from_sq, to_sq, pt, popup), 48))
        popup.open()

    def _finish_promotion(self, from_sq, to_sq, piece_type, popup):
        move = chess.Move(from_sq, to_sq, promotion=piece_type)
        if move in self.board.legal_moves:
            self.commit_move(move)
        popup.dismiss()

    def go_start(self): self._rebuild_to_index(0)
    def go_end(self): self._rebuild_to_index(len(self.moves))
    def previous_move(self):
        if self.index: self._rebuild_to_index(self.index - 1)
    def next_move(self):
        if self.index < len(self.moves): self._rebuild_to_index(self.index + 1)

    def clear_analysis(self):
        self.analysis_rows = []
        self.eval_history = [0.0]
        if hasattr(self, "graph"):
            self.graph.set_values(self.eval_history)
        if hasattr(self, "analysis_label"):
            self.analysis_label.text = "Game changed · run Analyze to refresh the review."
            self.best_move_label.text = "Best move: —"
            self.stats_label.text = "Game statistics: not analyzed yet"

    def new_game(self):
        self.start_board = chess.Board()
        self.moves = []
        self.index = 0
        self.board = self.start_board.copy()
        self.clear_analysis()
        self.selected_square = None
        self.refresh()

    def import_pgn(self):
        layout = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        editor = TextInput(hint_text="Paste a PGN game here…", multiline=True)
        layout.add_widget(editor)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        layout.add_widget(row)
        popup = Popup(title="Import PGN", content=layout, size_hint=(0.94, 0.82))
        row.add_widget(make_button("Load", lambda: self._load_pgn_text(editor.text, popup), 42))
        row.add_widget(make_button("Cancel", popup.dismiss, 42))
        popup.open()

    def _load_pgn_text(self, text, popup):
        try:
            start, moves = parse_pgn(text)
            test = start.copy()
            for move in moves:
                test.push(move)
            self.start_board = start
            self.moves = moves
            self.index = len(moves)
            self.board = test
            self.selected_square = None
            self.clear_analysis()
            self.analysis_label.text = f"PGN imported · {len(moves)} plies. Run Analyze for review."
            self.refresh()
            popup.dismiss()
        except Exception as exc:
            self.notify(f"PGN import error: {exc}")

    def make_pgn(self):
        return build_pgn(self.start_board, self.moves)

    def copy_pgn(self):
        Clipboard.copy(str(self.make_pgn()))
        self.notify("PGN copied to clipboard")

    def save_pgn(self):
        path = Path(self.user_data_dir) / "chess_review_game.pgn"
        try:
            exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
            path.write_text(self.make_pgn().accept(exporter), encoding="utf-8")
            self.notify(f"PGN saved in app storage: {path.name}")
        except OSError as exc:
            self.notify(f"Save failed: {exc}")

    def copy_fen(self):
        Clipboard.copy(self.board.fen())
        self.notify("Current FEN copied")

    def engine_dialog(self):
        layout = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        field = TextInput(text=self.engine_path, hint_text="Stockfish executable path", multiline=False)
        layout.add_widget(field)
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        layout.add_widget(row)
        popup = Popup(title="Stockfish engine path", content=layout, size_hint=(0.94, 0.36))
        def save():
            self.engine_path = field.text.strip()
            popup.dismiss()
            self.analysis_label.text = "Engine path saved. The executable must match this Android ABI and be runnable."
        row.add_widget(make_button("Save", save, 42))
        row.add_widget(make_button("Cancel", popup.dismiss, 42))
        popup.open()

    def find_engine(self):
        candidates = [self.engine_path, os.environ.get("STOCKFISH_EXECUTABLE"),
                      shutil.which("stockfish"), "/usr/bin/stockfish", "/usr/games/stockfish"]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return None

    def analyze_game(self):
        if self.analysis_running:
            self.notify("Analysis is already running")
            return
        path = self.find_engine()
        if not path:
            self.analysis_label.text = ("Stockfish not available. Add a runnable engine path. "
                                        "The current phone needs an ARMv7 32-bit engine; the existing ARM64 binary will not run.")
            return
        self.analysis_running = True
        self.analysis_label.text = "Stockfish analyzing the game…"
        self.best_move_label.text = "Best move: calculating…"
        snapshot = (self.start_board.copy(), list(self.moves))
        threading.Thread(target=self._analyze_worker, args=(path, snapshot), daemon=True).start()

    def _analyze_worker(self, path, snapshot):
        start, moves = snapshot
        engine = None
        try:
            engine = chess.engine.SimpleEngine.popen_uci(path, timeout=20)
            result = analyze_position_sequence(engine, start, moves, depth=10)
        except Exception as exc:
            result = {"error": str(exc)}
        finally:
            if engine is not None:
                try: engine.quit()
                except Exception: pass
        Clock.schedule_once(lambda _dt: self._analysis_complete(result), 0)

    def _analysis_complete(self, result):
        self.analysis_running = False
        if result.get("error"):
            self.analysis_label.text = "Analysis failed: " + result["error"]
            return
        self.analysis_rows = result["rows"]
        self.eval_history = result["evaluations"]
        self.graph.set_values(self.eval_history)
        summary = summarize(self.analysis_rows)
        counts = summary["counts"]
        avg_white = summary["averages"]["White"]
        avg_black = summary["averages"]["Black"]
        self.analysis_label.text = (f"Analysis complete · {len(self.analysis_rows)} plies · "
                                    f"Final evaluation {result['final_eval']:+.2f}")
        self.best_move_label.text = f"Best move in final position: {result['best_move']}"
        self.stats_label.text = (
            f"Best {counts['Best']} · Excellent {counts['Excellent']} · Good {counts['Good']}\n"
            f"Inaccuracy {counts['Inaccuracy']} · Mistake {counts['Mistake']} · Blunder {counts['Blunder']}\n"
            f"Average CPL: White {avg_white:.1f} · Black {avg_black:.1f}"
        )
        self.notify("Game analysis completed")

    def move_report(self):
        if not self.analysis_rows:
            self.notify("Run a successful Stockfish analysis first")
            return
        report_text = format_move_report(self.analysis_rows)
        label = Label(text=report_text, size_hint_y=None, color=TEXT,
                      font_size="12sp", halign="left", valign="top")
        label.bind(texture_size=lambda w, s: setattr(w, "height", s[1]))
        label.bind(width=lambda w, value: setattr(w, "text_size", (value, None)))
        scroll = ScrollView(do_scroll_x=True)
        scroll.add_widget(label)
        Popup(title="Move report", content=scroll, size_hint=(0.96, 0.82)).open()

    def notify(self, message):
        popup = Popup(title="Chess Review Lab", content=Label(text=str(message), color=TEXT),
                      size_hint=(0.88, None), height=dp(130), auto_dismiss=True)
        popup.open()
        Clock.schedule_once(lambda _dt: popup.dismiss(), 2.5)


if __name__ == "__main__":
    ChessReviewApp().run()
