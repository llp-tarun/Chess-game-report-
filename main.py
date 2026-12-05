"""Chess Review Lab — KivyMD 1.2.0 + python-chess.

Full KivyMD interface with a touch chessboard, PGN import/export,
move navigation, Stockfish analysis, evaluation graph, move report,
and game statistics. Keep this file beside the project's other modules.
"""
from __future__ import annotations

from crash_diagnostics import install, mark, log_exception, read_report

install()
mark("Loading application modules")

import hashlib
import os
import shutil
import stat
import threading
import urllib.request
import zipfile
from pathlib import Path

mark("Importing python-chess")
import chess
import chess.engine
import chess.pgn
mark("python-chess imported")

mark("Importing Kivy and KivyMD")
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView

from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.button import MDRaisedButton, MDFlatButton, MDIconButton
from kivymd.uix.card import MDCard
from kivymd.uix.gridlayout import MDGridLayout
from kivymd.uix.label import MDLabel
from kivymd.uix.menu import MDDropdownMenu
from kivymd.uix.list import TwoLineListItem
from kivymd.uix.textfield import MDTextField
from kivymd.uix.toolbar import MDTopAppBar
mark("KivyMD imported")

from chess_review.chess_board import ChessBoard
from chess_review.evaluation_graph import EvaluationGraph
from analysis import analyze_position_sequence
from game_review import parse_pgn, build_pgn
from game_statistics import calculate_accuracy, summarize
mark("Chess Review Lab modules imported")

BASE = Path(__file__).resolve().parent
PIECE_SHEET = BASE / "assets" / "pieces" / "pieces.png"

BG = (0.035, 0.050, 0.065, 1)
SURFACE = (0.085, 0.115, 0.135, 1)
SURFACE_ALT = (0.11, 0.15, 0.17, 1)
ACCENT = (0.18, 0.48, 0.40, 1)
TEXT = (0.94, 0.96, 0.94, 1)
MUTED = (0.66, 0.73, 0.74, 1)

STOCKFISH_URL = (
    "https://github.com/llp-tarun/Chess-game-report-/"
    "releases/download/v1.0-stockfish/"
    "stockfish-android-armv7-neon-pie.zip"
)
STOCKFISH_SHA256 = (
    "3db4b9114fec100d1b8cb6caa0904ec3972082996d619db72c6192521f6e0a08"
)


def md_label(text, height=30, color=TEXT, style="Body1", markup=False,
             halign="left"):
    label = MDLabel(
        text=str(text), size_hint_y=None, height=dp(height),
        theme_text_color="Custom", text_color=color,
        font_style=style, markup=markup, halign=halign,
        valign="middle",
    )
    label.bind(size=lambda w, s: setattr(w, "text_size", s))
    return label


def md_button(text, callback, height=44, flat=False, icon=None):
    cls = MDFlatButton if flat else MDRaisedButton
    button = cls(text=text, size_hint_y=None, height=dp(height))
    if not flat:
        button.md_bg_color = ACCENT
        button.text_color = TEXT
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
        self.analysis_depth = 14
        self.engine_path = ""
        self.piece_sheet_texture = None
        self._piece_textures = {}
        self._dialogs = []

    # ------------------------------ KivyMD app shell ------------------
    def build(self):
        self.title = "Chess Review Lab"
        self.theme_cls.theme_style = "Dark"
        self.theme_cls.primary_palette = "Teal"
        self.theme_cls.accent_palette = "Green"
        Window.clearcolor = BG

        shell = MDBoxLayout(orientation="vertical", md_bg_color=BG, spacing=0)
        self.toolbar = MDTopAppBar(
            title="Chess Review Lab",
            elevation=3,
            md_bg_color=SURFACE,
            specific_text_color=TEXT,
            left_action_items=[["chess-rook", lambda *_: self.show_about()]],
            right_action_items=[["file-import-outline", lambda *_: self.import_pgn()],
                                ["refresh", lambda *_: self.new_game()]],
        )
        shell.add_widget(self.toolbar)

        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        self.content = MDBoxLayout(
            orientation="vertical", spacing=dp(10), padding=[dp(10), dp(10)],
            size_hint_y=None,
        )
        self.content.bind(minimum_height=self.content.setter("height"))
        scroll.add_widget(self.content)
        shell.add_widget(scroll)

        self._build_dashboard(self.content)
        self.refresh()
        self.update_move_review()
        self.update_best_move_arrow()
        return shell

    def _card(self, parent, height=None, padding=10, spacing=6):
        card = MDCard(
            orientation="vertical",
            padding=dp(padding),
            spacing=dp(spacing),
            size_hint_y=None,
            height=dp(height) if height is not None else 0,
            radius=[dp(13)],
            md_bg_color=SURFACE,
            elevation=2,
        )
    
        if height is None:
            card.bind(minimum_height=card.setter("height"))
    
        parent.add_widget(card)
        return card
    def _build_dashboard(self, root):
        intro = MDBoxLayout(orientation="vertical", size_hint_y=None,
                            height=dp(48), spacing=dp(2))
        intro.add_widget(md_label("GAME ANALYSIS STUDIO", 24, TEXT, "H6"))
        intro.add_widget(md_label("Play · Import · Analyze · Review", 20, MUTED, "Caption"))
        root.add_widget(intro)

        self.status_label = md_label("White to move", 28, MUTED, "Subtitle1", halign="center")
        root.add_widget(self.status_label)

        board_card = self._card(root, padding=dp(5), spacing=0)
        self.board_widget = ChessBoard(self)
        board_card.add_widget(self.board_widget)
        # The chessboard widget determines its own square layout.
        board_card.height = dp(min(540, max(290, Window.width - dp(8))))

        review_card = self._card(root, height=dp(145), padding=12)
        review_card.add_widget(md_label("MOVE REVIEW", 24, MUTED, "Caption"))
        self.move_review_label = md_label(
            "[b]GAME REVIEW[/b]\nPlay a game or import a PGN, then analyze.",
            100, TEXT, "Body1", True,
        )
        review_card.add_widget(self.move_review_label)

        nav_card = self._card(root, height=dp(62), padding=6, spacing=2)
        nav = MDGridLayout(cols=5, spacing=dp(9), size_hint_y=None, height=dp(48),)
        for icon,fn in [('skip-backward',self.go_start),('chevron-left',self.previous_move),('chevron-right',self.next_move),('skip-forward',self.go_end),('restart',self.new_game)]: nav.add_widget(MDIconButton(icon=icon,on_release=lambda _,f=fn:f()))
        nav_card.add_widget(nav)

        moves_card = self._card(root, height=dp(75), padding=10)
        moves_card.add_widget(md_label("MOVES", 20, MUTED, "Caption"))
        self.moves_label = md_label("Moves: —", 42, TEXT, "Body2")
        moves_card.add_widget(self.moves_label)

        analysis_card = self._card(root, height=dp(155), padding=10, spacing=dp(5))
        analysis_card.add_widget(md_label("ENGINE ANALYSIS", 20, MUTED, "Caption"))
        self.analysis_label = md_label("Ready. Analyze a played or imported game. \n default engine is selected,if needed select downloaded engine", 40, TEXT)
        analysis_card.add_widget(self.analysis_label)
        # Preset depth selector: tap the button to open the dropdown menu.
        self.depth_button = md_button(
            "Analysis depth: 12  ▼", self.choose_analysis_depth, 42, flat=False
        )
        self.depth_button.size_hint_x = None
        self.depth_button.width = dp(225)
        self.depth_button.md_bg_color = (0.12, 0.55, 0.45, 1)
        self.depth_button.text_color = (1, 1, 1, 1)
        analysis_card.add_widget(self.depth_button)
        self.depth_menu = MDDropdownMenu(
            caller=self.depth_button,
            width_mult=4,
            max_height=dp(300),
            items=[
                {
                    "viewclass": "TwoLineListItem",
                    "text": title,
                    "secondary_text": caption,
                    "height": dp(64),
                    "on_release": (lambda d=depth: self.set_analysis_depth(d)),
                }
                for depth, title, caption in [
                    (8, "Quick · Depth 8", "Fast overview · best for a quick check"),
                    (12, "Standard · Depth 12", "Everyday review · recommended on phones"),
                    (14, "Detailed · Depth 16", "More careful review · takes longer"),
                    (17, "Deep · Depth 17", "significantly slower"),
                    (20, "Very deep · Depth 24", "Maximum preset · use for critical positions"),
                ]
            ],
        )
        self.best_move_label = md_label("Best move: —", 24, TEXT, "Subtitle2")
        analysis_card.add_widget(self.best_move_label)

        graph_card = self._card(root, height=dp(205), padding=10)
        graph_card.add_widget(md_label("EVALUATION · WHITE'S PERSPECTIVE", 24, MUTED, "Caption"))
        self.graph = EvaluationGraph()
        self.graph.size_hint_y = None
        self.graph.height = dp(155)
        graph_card.add_widget(self.graph)

        stats_card = self._card(root, height=dp(145), padding=12)
        stats_card.add_widget(md_label("GAME STATISTICS", 22, MUTED, "Caption"))
        self.stats_label = md_label("Not analyzed yet", 105, TEXT, "Body2", True)
        stats_card.add_widget(self.stats_label)

        actions_card = self._card(root, height=dp(150), padding=8, spacing=7)
        actions_card.add_widget(md_label("ACTIONS", 22, MUTED, "Caption"))
        actions = MDGridLayout(cols=3, spacing=dp(6), size_hint_y=None, height=dp(100))
        for text, action in (
            ("Analyze", self.analyze_game), ("Engine", self.choose_engine),
            ("Move report", self.move_report), ("Import PGN", self.import_pgn),
            ("Paste PGN", self.paste_pgn), ("Copy PGN", self.copy_pgn),
            ("Save PGN", self.save_pgn), ("Diagnostics", self.show_diagnostics),
        ):
            actions.add_widget(md_button(text, action, 44))
        actions_card.add_widget(actions)
        fen_row = MDBoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        fen_row.add_widget(md_button("Copy FEN", self.copy_fen, 40, flat=True))
        fen_row.add_widget(md_button("About", self.show_about, 40, flat=True))
        actions_card.add_widget(fen_row)

    # ------------------------------ pieces ----------------------------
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
        y = 256 if piece.color else 0
        texture = self.piece_sheet_texture.get_region(col * 256, y, 256, 256)
        self._piece_textures[key] = texture
        return texture

    # ------------------------------ engine ----------------------------
    @staticmethod
    def _is_armv7_elf(path):
        try:
            with open(path, "rb") as file:
                header = file.read(20)
            return (len(header) >= 20 and header[:4] == b"\x7fELF"
                    and header[4] == 1 and header[5] == 1
                    and header[18:20] == b"\x28\x00")
        except (OSError, TypeError):
            return False

    def download_stockfish(self):
        folder = Path(self.user_data_dir) / "stockfish"
        folder.mkdir(parents=True, exist_ok=True)
        binary = folder / "stockfish"
        archive_path = folder / "stockfish.zip"
        partial = folder / "stockfish.zip.part"

        if binary.is_file() and self._is_armv7_elf(binary):
            os.chmod(binary, binary.stat().st_mode | stat.S_IXUSR)
            return str(binary)

        if partial.exists():
            partial.unlink()
        urllib.request.urlretrieve(STOCKFISH_URL, str(partial))
        digest = hashlib.sha256()
        with partial.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest().lower() != STOCKFISH_SHA256:
            partial.unlink(missing_ok=True)
            raise ValueError("Stockfish ZIP checksum verification failed.")
        os.replace(str(partial), str(archive_path))

        base = os.path.realpath(str(folder))
        with zipfile.ZipFile(str(archive_path), "r") as archive:
            for member in archive.infolist():
                target = os.path.realpath(os.path.join(str(folder), member.filename))
                if not (target == base or target.startswith(base + os.sep)):
                    raise ValueError("Unsafe path found in Stockfish archive.")
            archive.extractall(str(folder))
        archive_path.unlink(missing_ok=True)

        found = None
        for root, _dirs, files in os.walk(str(folder)):
            for filename in files:
                candidate = os.path.join(root, filename)
                if candidate != str(binary) and self._is_armv7_elf(candidate):
                    found = candidate
                    break
            if found:
                break
        if not found and binary.is_file() and self._is_armv7_elf(binary):
            found = str(binary)
        if not found:
            raise FileNotFoundError("No 32-bit ARM Stockfish executable found in ZIP.")
        if os.path.abspath(found) != os.path.abspath(str(binary)):
            shutil.copy2(found, str(binary))
        os.chmod(str(binary), os.stat(str(binary)).st_mode | stat.S_IXUSR)
        return str(binary)

    def find_engine(self):
        downloaded = os.path.join(self.user_data_dir, "stockfish", "stockfish")
        candidates = [self.engine_path, os.environ.get("STOCKFISH_EXECUTABLE"),
                      downloaded, shutil.which("stockfish"), "/usr/bin/stockfish",
                      "/usr/games/stockfish"]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return None

    def choose_analysis_depth(self):
        """Open the preset depth dropdown."""
        self.depth_menu.open()

    def set_analysis_depth(self, depth):
        """Apply a preset depth to the next game analysis."""
        self.analysis_depth = int(depth)
        self.depth_button.text = f"Analysis depth: {self.analysis_depth}  ▼"
        self.depth_menu.dismiss()
        self.notify(f"Analysis depth set to {self.analysis_depth}")

    def analyze_game(self):
        if self.analysis_running:
            self.notify("Analysis is already running.")
            return
        if not self.moves:
            self.notify("Play a game or import a PGN before analyzing.")
            return
        path = self.find_engine()
        self.analysis_running = True
        self.analysis_label.text = "Preparing Stockfish…" if not path else "Analyzing game…"
        self.best_move_label.text = "Best move: calculating…"
        snapshot = (self.start_board.copy(), list(self.moves), self.analysis_depth)
        threading.Thread(target=self._analyze_worker, args=(path, snapshot), daemon=True).start()

    def _analyze_worker(self, path, snapshot):
        start, moves, depth = snapshot
        engine = None
        try:
            if not path:
                path = self.download_stockfish()
            if not path or not os.path.isfile(path):
                raise FileNotFoundError("Stockfish executable not found.")
            engine = chess.engine.SimpleEngine.popen_uci(path, timeout=30)
            result = analyze_position_sequence(engine, start, moves, depth=depth)
        except Exception as exc:
            result = {"error": f"{type(exc).__name__}: {exc}"}
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    pass
        Clock.schedule_once(lambda _dt: self._analysis_complete(result), 0)

    def _analysis_complete(self, result):
        self.analysis_running = False
        if result.get("error"):
            self.analysis_label.text = "Analysis failed: " + result["error"]
            self.notify("Analysis failed. Check the status message.")
            return
        self.analysis_rows = result["rows"]
        self.eval_history = result["evaluations"]
        self.graph.set_values(self.eval_history)
        self.update_best_move_arrow()
        self.update_move_review()
        summary = summarize(self.analysis_rows)
        counts = summary["counts"]
        averages = summary["averages"]
        accuracy = calculate_accuracy(self.analysis_rows)
        self.analysis_label.text = (
            f"Analysis complete · {len(self.analysis_rows)} plies · "
            f"Final evaluation {result['final_eval']:+.2f}"
        )
        self.best_move_label.text = f"Best move in final position: {result['best_move']}"
        self.stats_label.text = (
            self.make_accuracy_text(accuracy) + "\n\n"
            f"White — Best {counts['White']['Best']} · Excellent {counts['White']['Excellent']} · Good {counts['White']['Good']}\n"
f"Black — Best {counts['Black']['Best']} · Excellent {counts['Black']['Excellent']} · Good {counts['Black']['Good']}\n"f"White — Inaccuracy {counts['White']['Inaccuracy']} · Mistake {counts['White']['Mistake']} · Blunder {counts['White']['Blunder']}\n"
f"Black — Inaccuracy {counts['Black']['Inaccuracy']} · Mistake {counts['Black']['Mistake']} · Blunder {counts['Black']['Blunder']}"
        )
        self.notify("Game analysis completed.")

    @staticmethod
    def make_accuracy_text(accuracy):
        def fmt(value):
            return "—" if value is None else f"{value:.1f}%"
        return ("[b]GAME ACCURACY[/b]\n"
                f"[color=70D69A]WHITE[/color]  [b]{fmt(accuracy.get('White'))}[/b]     "
                f"[color=70B9E8]BLACK[/color]  [b]{fmt(accuracy.get('Black'))}[/b]")

    # ------------------------------ board/moves ----------------------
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
        self.status_label.text = f"{status}  ·  Ply {self.index}/{len(self.moves)}"
        temp = self.start_board.copy()
        san_items = []
        for move in self.moves[:self.index]:
            san = temp.san(move)
            if temp.turn:
                san_items.append(f"{temp.fullmove_number}. {san}")
            elif san_items:
                san_items[-1] += f" {san}"
            temp.push(move)
        self.moves_label.text = "   ".join(san_items[-10:]) if san_items else "Moves: —"

    def _rebuild_to_index(self, index):
        self.index = max(0, min(index, len(self.moves)))
        self.board = self.start_board.copy()
        for move in self.moves[:self.index]:
            if move not in self.board.legal_moves:
                break
            self.board.push(move)
        self.selected_square = None
        self.refresh()
        self.update_best_move_arrow()
        self.update_move_review()

    def update_move_review(self):
        if not hasattr(self, "move_review_label"):
            return
        if not self.analysis_rows:
            self.move_review_label.text = "[b]GAME REVIEW[/b]\nRun Analyze to generate move-by-move feedback."
            return
        if self.index == 0:
            self.move_review_label.text = "[b]GAME REVIEW[/b]\nStarting position · Press Next."
            return
        i = self.index - 1
        if i >= len(self.analysis_rows):
            self.move_review_label.text = "No review available for this move."
            return
        row = self.analysis_rows[i]
        colors = {"Best": "70D69A", "Excellent": "70D69A", "Good": "9BCB83",
                  "Inaccuracy": "E8C45A", "Mistake": "E99A50", "Blunder": "E66B6B"}
        kind = row.get("classification", "Unknown")
        self.move_review_label.text = (
            f"[b]MOVE {row.get('ply', self.index)} · {row.get('side', '')}[/b]\n"
            f"[size=22sp][color=#{colors.get(kind, 'FFFFFF')}][b]{kind.upper()}[/b][/color][/size]\n"
            f"Played: {row.get('san', '—')}    Best: {row.get('best', '—')}\n"
            f"Centipawn loss: {row.get('loss', 0)} cp    "
            f"Evaluation: {float(row.get('evaluation', 0.0)):+.2f}"
        )

    def update_best_move_arrow(self):
        if not hasattr(self, "board_widget"):
            return
        if not self.analysis_rows or self.index == 0:
            self.board_widget.set_best_move(None)
            return
        row_index = self.index - 1
        if row_index >= len(self.analysis_rows):
            self.board_widget.set_best_move(None)
            return
        self.board_widget.set_best_move(self.analysis_rows[row_index].get("best_uci"))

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
        self.update_move_review()
        self.update_best_move_arrow()

    def show_promotion(self, from_sq, to_sq):
        box = MDBoxLayout(orientation="horizontal", spacing=dp(5), padding=dp(8))
        popup = Popup(title="Promote pawn", content=box, size_hint=(0.96, None), height=dp(125))
        for label, piece_type in (("Queen", chess.QUEEN), ("Rook", chess.ROOK),
                                  ("Bishop", chess.BISHOP), ("Knight", chess.KNIGHT)):
            box.add_widget(md_button(label, lambda p=piece_type: self._finish_promotion(from_sq, to_sq, p, popup), 48))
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

    def new_game(self):
        self.start_board = chess.Board()
        self.board = self.start_board.copy()
        self.moves = []
        self.index = 0
        self.selected_square = None
        self.clear_analysis()
        self.refresh()
        self.update_move_review()
        self.update_best_move_arrow()

    def clear_analysis(self):
        self.analysis_rows = []
        self.eval_history = [0.0]
        if hasattr(self, "graph"):
            self.graph.set_values(self.eval_history)
        if hasattr(self, "analysis_label"):
            self.analysis_label.text = "Game changed · run Analyze to refresh the review."
            self.best_move_label.text = "Best move: —"
            self.stats_label.text = "Not analyzed yet"
        if hasattr(self, "board_widget"):
            self.board_widget.set_best_move(None)

    # ------------------------------ dialogs/actions ------------------
    def choose_engine(self):
        layout = MDBoxLayout(orientation="vertical", padding=dp(8), spacing=dp(8))
        chooser = FileChooserListView(path="/storage/emulated/0", filters=["*"],
                                      dirselect=False, multiselect=False)
        layout.add_widget(chooser)
        buttons = MDBoxLayout(size_hint_y=None, height=dp(48), spacing=dp(6))
        popup = Popup(title="Select Stockfish executable", content=layout,
                      size_hint=(0.96, 0.9))
        def choose(*_):
            if not chooser.selection:
                self.notify("Select the engine file first.")
                return
            selected = chooser.selection[0]
            if not os.path.isfile(selected):
                self.notify("Select a file, not a folder.")
                return
            self.engine_path = selected
            popup.dismiss()
            self.notify("Stockfish path selected.")
        buttons.add_widget(md_button("Select", choose, 42))
        buttons.add_widget(md_button("Cancel", popup.dismiss, 42, flat=True))
        layout.add_widget(buttons)
        popup.open()

    def import_pgn(self):
        layout = MDBoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        editor = MDTextField(hint_text="Paste PGN here", multiline=True,
                             mode="rectangle", size_hint_y=None, height=dp(230))
        layout.add_widget(editor)
        buttons = MDBoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = Popup(title="Import PGN", content=layout, size_hint=(0.95, 0.72))
        buttons.add_widget(md_button("Load game", lambda: self._load_pgn_text(editor.text, popup), 42))
        buttons.add_widget(md_button("Cancel", popup.dismiss, 42, flat=True))
        layout.add_widget(buttons)
        popup.open()

    def paste_pgn(self):
        """Load PGN text directly from the Android clipboard."""
        try:
            text = Clipboard.paste()
            if not text or not text.strip():
                self.notify("Clipboard is empty. Copy a PGN first.")
                return
            self._load_pgn_text(text, None)
        except Exception as exc:
            self.notify(f"Clipboard error: {exc}")

    def _load_pgn_text(self, text, popup=None):
        try:
            start, moves = parse_pgn(text)
            board = start.copy()
            for move in moves:
                if move not in board.legal_moves:
                    raise ValueError("PGN contains an illegal move.")
                board.push(move)
            self.start_board = start
            self.moves = moves
            self.index = len(moves)
            self.board = board
            self.selected_square = None
            self.clear_analysis()
            self.refresh()
            self.update_move_review()
            self.update_best_move_arrow()
            if popup is not None:
                popup.dismiss()
            self.notify(f"Imported PGN · {len(moves)} plies.")
        except Exception as exc:
            self.notify(f"PGN import error: {exc}")

    def make_pgn(self):
        return build_pgn(self.start_board, self.moves)

    def copy_pgn(self):
        Clipboard.copy(str(self.make_pgn()))
        self.notify("PGN copied to clipboard.")

    def save_pgn(self):
        path = Path(self.user_data_dir) / "chess_review_game.pgn"
        try:
            exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
            path.write_text(self.make_pgn().accept(exporter), encoding="utf-8")
            self.notify(f"Saved in app storage: {path.name}")
        except OSError as exc:
            self.notify(f"Save failed: {exc}")

    def copy_fen(self):
        Clipboard.copy(self.board.fen())
        self.notify("Current FEN copied.")

    def move_report(self):
        if not self.analysis_rows:
            self.notify("Run a successful analysis first.")
            return
        content = MDBoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8), size_hint_y=None)
        content.bind(minimum_height=content.setter("height"))
        content.add_widget(md_label("MOVE-BY-MOVE REVIEW", 34, TEXT, "H6"))
        colors = {"Best": (0.25, 0.72, 0.43, 1), "Excellent": (0.40, 0.72, 0.52, 1),
                  "Good": (0.55, 0.72, 0.42, 1), "Inaccuracy": (0.88, 0.73, 0.28, 1),
                  "Mistake": (0.91, 0.48, 0.25, 1), "Blunder": (0.85, 0.29, 0.29, 1)}
        for row in self.analysis_rows:
            card = self._report_card(row, colors)
            content.add_widget(card)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        scroll.add_widget(content)
        Popup(title="Chess Game Review", content=scroll, size_hint=(0.96, 0.9)).open()

    def _report_card(self, row, colors):
        card = MDCard(orientation="vertical", padding=dp(10), spacing=dp(3),
                      size_hint_y=None, height=dp(142), radius=[dp(10)],
                      md_bg_color=SURFACE_ALT, elevation=1)
        ply = row.get("ply", 0)
        card.add_widget(md_label(f"Move {(ply + 1) // 2} · {row.get('side', '')}", 24, TEXT, "Subtitle2"))
        kind = row.get("classification", "Unknown")
        card.add_widget(md_label(kind.upper(), 22, colors.get(kind, MUTED), "Button"))
        card.add_widget(md_label(f"Played: {row.get('san', '—')}    Best: {row.get('best', '—')}", 24))
        card.add_widget(md_label(f"Centipawn loss: {row.get('loss', 0)} cp", 22, MUTED))
        try: ev = f"{float(row.get('evaluation', 0)):+.2f}"
        except (ValueError, TypeError): ev = str(row.get("evaluation", "—"))
        card.add_widget(md_label(f"Position evaluation: {ev}", 22))
        return card

    def show_diagnostics(self):
        """Show the startup/crash log so it can be copied on the phone."""
        report, path = read_report()
        if path:
            heading = "Diagnostic report · " + path
        else:
            heading = "Diagnostic report · storage location unavailable"
        layout = MDBoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))
        layout.add_widget(md_label(heading, 42, MUTED, "Caption"))
        editor = MDTextField(
            text=report[-12000:],
            multiline=True,
            readonly=True,
            size_hint_y=1,
            mode="rectangle",
        )
        layout.add_widget(editor)
        buttons = MDBoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = Popup(title="Diagnostics", content=layout, size_hint=(0.96, 0.9))
        buttons.add_widget(md_button(
            "Copy report",
            lambda: (Clipboard.copy(report), self.notify("Diagnostic report copied.")),
            44,
        ))
        buttons.add_widget(md_button("Close", popup.dismiss, 44, flat=True))
        layout.add_widget(buttons)
        popup.open()

    def show_about(self):
        text = ("Chess Review Lab\n\nA chess game review app built with KivyMD, "
                "python-chess and Stockfish. Import a PGN or play moves on the board, "
                "then run engine analysis to see evaluations, move classifications and statistics.")
        box = MDBoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        box.add_widget(md_label(text, 150, TEXT))
        box.add_widget(md_button("Close", lambda: popup.dismiss(), 42))
        popup = Popup(title="About Chess Review Lab", content=box,
                      size_hint=(0.9, None), height=dp(250))
        popup.open()

    def notify(self, message):
        box = MDBoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        box.add_widget(md_label(str(message), 64, TEXT, halign="center"))
        popup = Popup(title="Chess Review Lab", content=box,
                      size_hint=(0.88, None), height=dp(145), auto_dismiss=True)
        popup.open()
        Clock.schedule_once(lambda _dt: popup.dismiss(), 2.8)


if __name__ == "__main__":
    mark("Starting ChessReviewApp.run()")
    try:
        ChessReviewApp().run()
    except BaseException:
        log_exception("APPLICATION STARTUP OR RUNTIME FAILURE")
        raise
