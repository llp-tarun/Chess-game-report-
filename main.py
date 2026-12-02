"""Chess Review Lab - KivyMD + python-chess.

The app includes a touch board, PGN import/export, move navigation,
Stockfish UCI analysis, a White-perspective evaluation graph, and statistics.
Stockfish is deliberately not bundled: an Android executable matching the
phone's ABI must be supplied separately.
"""
from __future__ import annotations
import hashlib
import os
import shutil
import threading
from pathlib import Path
import zipfile
import urllib.request
import stat
import chess
import chess.pgn
import chess.engine
from game_statistics import calculate_accuracy,summarize
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.filechooser import FileChooserListView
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
    def _is_armv7_elf(self, path):
        try:
            with open(path, "rb") as f:
                header = f.read(20)
    
            return (
                len(header) >= 20
                and header[:4] == b"\x7fELF"
                and header[4] == 1       # 32-bit ELF
                and header[5] == 1       # Little-endian
                and header[18:20] == b"\x28\x00"  # ARM
            )
        except OSError:
            return False
    
    
    def download_stockfish(self):
        url = (
            "https://github.com/llp-tarun/Chess-game-report-/"
            "releases/download/v1.0-stockfish/"
            "stockfish-android-armv7-neon-pie.zip"
        )
    
        expected_sha256 = (
            "3db4b9114fec100d1b8cb6caa0904ec3972082996d619db72c6192521f6e0a08"
        )
    
        folder = os.path.join(self.user_data_dir, "stockfish")
        os.makedirs(folder, exist_ok=True)
    
        engine_path = os.path.join(folder, "stockfish")
        zip_path = os.path.join(folder, "stockfish.zip")
        temp_zip = zip_path + ".part"
    
        # Reuse a previously downloaded, compatible engine.
        if (
            os.path.isfile(engine_path)
            and self._is_armv7_elf(engine_path)
        ):
            os.chmod(
                engine_path,
                os.stat(engine_path).st_mode | stat.S_IXUSR
            )
            return engine_path
    
        try:
            if os.path.exists(temp_zip):
                os.remove(temp_zip)
    
            urllib.request.urlretrieve(url, temp_zip)
    
            # Verify the downloaded archive.
            digest = hashlib.sha256()
    
            with open(temp_zip, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    digest.update(chunk)
    
            if digest.hexdigest() != expected_sha256:
                raise ValueError("Stockfish ZIP checksum does not match.")
    
            os.replace(temp_zip, zip_path)
    
            # Extract only entries that stay inside the Stockfish folder.
            with zipfile.ZipFile(zip_path, "r") as archive:
                for member in archive.infolist():
                    destination = os.path.realpath(
                        os.path.join(folder, member.filename)
                    )
    
                    if not (
                        destination == os.path.realpath(folder)
                        or destination.startswith(
                            os.path.realpath(folder) + os.sep
                        )
                    ):
                        raise ValueError("Unsafe ZIP entry detected.")
    
                archive.extractall(folder)
    
            os.remove(zip_path)
    
            # Find the executable in the extracted files.
            engine_path = None
            
            for root, dirs, files in os.walk(folder):
                for filename in files:
                    candidate = os.path.join(root, filename)
            
                    if (
                        "stockfish" in filename.lower()
                        and self._is_armv7_elf(candidate)
                    ):
                        engine_path = candidate
                        break
            
                if engine_path is not None:
                    break
            
            if engine_path is None:
                raise FileNotFoundError(
                    "No compatible 32-bit ARM Stockfish executable found."
                )
            
            # Move executable to a predictable location.
            standard_path = os.path.join(folder, "stockfish")
            
            if os.path.abspath(engine_path) != os.path.abspath(standard_path):
                shutil.copy2(engine_path, standard_path)
                engine_path = standard_path
            
            os.chmod(
                engine_path,
                os.stat(engine_path).st_mode | stat.S_IXUSR
            )
            
            return engine_path
    
        except Exception:
            if os.path.exists(temp_zip):
                os.remove(temp_zip)
            raise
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
        self.move_review_label = Label(
    text="[b]GAME REVIEW[/b]\nSelect Next to review moves.",
    markup=True,
    size_hint_y=None,
    height=dp(115),
    color=TEXT,
    font_size="14sp",
    halign="left",
    valign="middle"
)

        self.move_review_label.bind(
            size=lambda w, s: setattr(w, "text_size", s)
        )
        
        root.add_widget(self.move_review_label)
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
                                 height=dp(110), color=MUTED, font_size="12sp",markup=True,
                                 halign="left", valign="middle")
        self.stats_label.bind(size=lambda w, s: setattr(w, "text_size", s))
        root.add_widget(self.stats_label)

        actions = GridLayout(cols=3, spacing=dp(5), size_hint_y=None, height=dp(88))
        for label, action in (("Analyze", self.analyze_game), ("Choose Engine", self.choose_engine),
                              ("Move report", self.move_report), ("Copy PGN", self.copy_pgn),
                              ("Save PGN", self.save_pgn), ("Copy FEN", self.copy_fen)):
            actions.add_widget(make_button(label, action, 40))
        root.add_widget(actions)
        self.refresh()
        return scroll
    
    def move_report(self):
        from kivy.uix.boxlayout import BoxLayout
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.label import Label
        from kivy.uix.popup import Popup
        from kivy.metrics import dp

        scroll = ScrollView(do_scroll_x=False)

        content = BoxLayout(
        orientation="vertical",
        spacing=dp(8),
        padding=dp(10),
        size_hint_y=None
    )
        content.bind(minimum_height=content.setter("height"))

        if not self.analysis_rows:
            content.add_widget(Label(
                text="Analyze a game first to generate the move report.",
            size_hint_y=None,
            height=dp(55)
        ))
        else:
            for row in self.analysis_rows:
                card = BoxLayout(
                orientation="vertical",
                spacing=dp(5),
                padding=dp(10),
                size_hint_y=None
            )
                card.bind(minimum_height=card.setter("height"))

                card.add_widget(Label(
                text=f"Move {row['ply']} · {row['side']}",
                size_hint_y=None,
                height=dp(28),
                halign="left"
            ))

                card.add_widget(Label(
                text=f"{row['san']}  —  {row['classification']}",
                size_hint_y=None,
                height=dp(32),
                halign="left"
            ))

                card.add_widget(Label(
                text=f"Best move: {row['best']}   |   CPL: {row['loss']}",
                size_hint_y=None,
                height=dp(28),
                halign="left"
            ))

                card.add_widget(Label(
                text=f"Evaluation: {row['evaluation']:+.2f}",
                size_hint_y=None,
                height=dp(25),
                halign="left"
            ))

                content.add_widget(card)

        scroll.add_widget(content)

        popup = Popup(
        title="Game Move Report",
        content=scroll,
        size_hint=(0.95, 0.88)
    )
        popup.open()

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
        self.update_best_move_arrow()
    
        # Refresh the move review whenever you navigate
        self.update_move_review()
            
    def update_move_review(self):
        if not hasattr(self, "move_review_label"):
            return
    
        if not self.analysis_rows:
            self.move_review_label.text = "Run Analyze Game first."
            return
    
        if self.index == 0:
            self.move_review_label.text = (
                "[b]GAME REVIEW[/b]\n"
                "Starting position · Press Next to review."
            )
            return
    
        row_index = self.index - 1
    
        if row_index < 0 or row_index >= len(self.analysis_rows):
            self.move_review_label.text = "No review available for this move."
            return
    
        row = self.analysis_rows[row_index]
    
        colors = {
            "Best": "70D69A",
            "Excellent": "70D69A",
            "Good": "9BCB83",
            "Inaccuracy": "E8C45A",
            "Mistake": "E99A50",
            "Blunder": "E66B6B"
        }
    
        classification = row["classification"]
        color = colors.get(classification, "FFFFFF")
    
        self.move_review_label.text = (
            f"[b]MOVE {row['ply']} · {row['side']}[/b]\n"
            f"[size=22sp][color=#{color}][b]"
            f"{classification.upper()}[/b][/color][/size]\n"
            f"Played: {row['san']}    Best: {row['best']}\n"
            f"Centipawn loss: {row['loss']} cp\n"
            f"Evaluation: {row['evaluation']:+.2f}"
        )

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
        if hasattr(self, "board_widget"):
            self.board_widget.set_best_move(None)
    def update_best_move_arrow(self):
        # No analysis available
        if not self.analysis_rows:
            self.board_widget.set_best_move(None)
            return
    
        # Position zero is the starting position.
        if self.index == 0:
            self.board_widget.set_best_move(None)
            return
    
        # The analysis row for the move just played.
        row_index = self.index - 1
    
        if row_index >= len(self.analysis_rows):
            self.board_widget.set_best_move(None)
            return
    
        row = self.analysis_rows[row_index]
    
        # Show Stockfish's best move from BEFORE the played move.
        self.board_widget.set_best_move(row.get("best_uci"))
    def new_game(self):
        self.start_board = chess.Board()
        self.moves = []
        self.index = 0
        self.board = self.start_board.copy()
    
        self.clear_analysis()
    
        self.selected_square = None
        self.refresh()
        self.update_best_move_arrow()
        self.update_move_review()
    
    def choose_engine(self):
        layout = BoxLayout(
            orientation="vertical",
            spacing=dp(8),
            padding=dp(8)
        )
    
        chooser = FileChooserListView(
            path="/storage/emulated/0",
            filters=["*"],
            dirselect=False,
            multiselect=False
        )
    
        layout.add_widget(chooser)
    
        buttons = BoxLayout(
            size_hint_y=None,
            height=dp(48),
            spacing=dp(8)
        )
    
        select_btn = Button(text="Select Engine")
        cancel_btn = Button(text="Cancel")
    
        buttons.add_widget(select_btn)
        buttons.add_widget(cancel_btn)
        layout.add_widget(buttons)
    
        popup = Popup(
            title="Select Stockfish Executable",
            content=layout,
            size_hint=(0.95, 0.9)
        )
    
        def select_file(instance):
            if not chooser.selection:
                self.notify("Please select the Stockfish executable")
                return
    
            engine_path = chooser.selection[0]
    
            if not os.path.isfile(engine_path):
                self.notify("Please select a file, not a folder")
                return
    
            self.engine_path = engine_path
            self.notify("Stockfish path selected")
            popup.dismiss()
    
        select_btn.bind(on_release=select_file)
        cancel_btn.bind(on_release=popup.dismiss)
    
        popup.open()
    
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
        chooser = FileChooserListView(path=str(Path.home()), dirselect=False)
        def save():
            self.engine_path = field.text.strip()
            popup.dismiss()
            self.analysis_label.text = "Engine path saved. The executable must match this Android ABI and be runnable."
        row.add_widget(make_button("Save", save, 42))
        row.add_widget(make_button("Cancel", popup.dismiss, 42))
        popup.open()
        
    def find_engine(self):
        downloaded_engine = os.path.join(
            self.user_data_dir,
            "stockfish",
            "stockfish"
        )
    
        candidates = [
            self.engine_path,
            os.environ.get("STOCKFISH_EXECUTABLE"),
            downloaded_engine,
            shutil.which("stockfish"),
            "/usr/bin/stockfish",
            "/usr/games/stockfish"
        ]
    
        for candidate in candidates:
            if (
                candidate
                and os.path.isfile(candidate)
                and os.access(candidate, os.X_OK)
            ):
                return candidate
    
        return None
    def analyze_game(self):
        if self.analysis_running:
            self.notify("Analysis is already running")
            return
    
        # Use a selected/system engine if available.
        # If none is found, the worker will download Stockfish.
        path = self.find_engine()
    
        self.analysis_running = True
        self.analysis_label.text = (
            "Preparing Stockfish..." if not path
            else "Stockfish analyzing the game..."
        )
        self.best_move_label.text = "Best move: calculating..."
    
        snapshot = (self.start_board.copy(), list(self.moves))
    
        threading.Thread(
            target=self._analyze_worker,
            args=(path, snapshot),
            daemon=True
        ).start()
    def _analyze_worker(self, path, snapshot):
        start, moves = snapshot
        engine = None
    
        try:
            # Download engine if it is not already available
            if not path:
                path = self.download_stockfish()
    
            if not path or not os.path.isfile(path):
                raise FileNotFoundError("Stockfish engine not found.")
    
            # Launch Stockfish
            engine = chess.engine.SimpleEngine.popen_uci(
                path,
                timeout=20
            )
    
            # Analyse the game
            result = analyze_position_sequence(
                engine,
                start,
                moves,
                depth=10
            )
    
        except Exception as exc:
            result = {"error": str(exc)}
    
        finally:
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    pass
    
        Clock.schedule_once(
            lambda _dt: self._analysis_complete(result), 0
        )
    
    def _analysis_complete(self, result):
        self.analysis_running = False
    
        if result.get("error"):
            self.analysis_label.text = "Analysis failed: " + result["error"]
            return
    
        self.analysis_rows = result["rows"]
        self.update_best_move_arrow()
        self.update_move_review()
        self.eval_history = result["evaluations"]
        self.graph.set_values(self.eval_history)
    
        # Game statistics
        summary = summarize(self.analysis_rows)
        counts = summary["counts"]
    
        avg_white = summary["averages"]["White"]
        avg_black = summary["averages"]["Black"]
    
        # Calculate accuracy FIRST
        accuracy = calculate_accuracy(self.analysis_rows)
        accuracy_text = self.make_accuracy_text(accuracy)
    
        # Analysis information
        self.analysis_label.text = (
            f"Analysis complete · {len(self.analysis_rows)} plies · "
            f"Final evaluation {result['final_eval']:+.2f}"
        )
    
        self.best_move_label.text = (
            f"Best move in final position: {result['best_move']}"
        )
    
        # Display report
        self.stats_label.text = (
            accuracy_text + "\n\n"
            f"Best {counts['Best']} · Excellent {counts['Excellent']} · "
            f"Good {counts['Good']}\n"
            f"Inaccuracy {counts['Inaccuracy']} · "
            f"Mistake {counts['Mistake']} · "
            f"Blunder {counts['Blunder']}\n"
            f"Average CPL: White {avg_white:.1f} · Black {avg_black:.1f}"
        )
    
        self.notify("Game analysis completed")
    

    def make_accuracy_text(self, accuracy):
        white = accuracy.get("White")
        black = accuracy.get("Black")

        def format_score(value):
            return "—" if value is None else f"{value:.1f}%"

        return (
        "[b]GAME ACCURACY[/b]\n"
        f"[color=70D69A]WHITE[/color]       "
        f"[b]{format_score(white)}[/b]\n"
        f"[color=70B9E8]BLACK[/color]       "
        f"[b]{format_score(black)}[/b]"
    )

    def move_report(self):
        if not self.analysis_rows:
            self.notify("Run a successful Stockfish analysis first")
            return

        from kivy.graphics import Color, RoundedRectangle

        content = BoxLayout(
            orientation="vertical",
            spacing=dp(9),
            padding=dp(10),
            size_hint_y=None
        )
        content.bind(minimum_height=content.setter("height"))

        # Report heading
        heading = Label(
            text="[b]MOVE-BY-MOVE REVIEW[/b]",
            markup=True,
            color=TEXT,
            font_size="17sp",
            size_hint_y=None,
            height=dp(35)
        )
        content.add_widget(heading)

        # Classification colours
        class_colors = {
            "Best": (0.25, 0.72, 0.43, 1),
            "Excellent": (0.40, 0.72, 0.52, 1),
            "Good": (0.55, 0.72, 0.42, 1),
            "Inaccuracy": (0.88, 0.73, 0.28, 1),
            "Mistake": (0.91, 0.48, 0.25, 1),
            "Blunder": (0.85, 0.29, 0.29, 1)
        }

        def add_text(parent, text, color=TEXT, size=13,
                     height=30, markup=False):
            label = Label(
                text=str(text),
                color=color,
                font_size=f"{size}sp",
                markup=markup,
                halign="left",
                valign="middle",
                size_hint_y=None,
                height=dp(height)
            )
            label.bind(
                size=lambda w, s: setattr(w, "text_size", s)
            )
            parent.add_widget(label)
            return label

        for row in self.analysis_rows:
            ply = row["ply"]
            move_number = (ply + 1) // 2
            side = row["side"]
            san = row["san"]
            best = row.get("best", "—")
            loss = row.get("loss", 0)
            classification = row.get("classification", "Unknown")
            evaluation = row.get("evaluation", 0.0)

            # Individual move card
            card = BoxLayout(
                orientation="vertical",
                spacing=dp(5),
                padding=dp(11),
                size_hint_y=None
            )

            card.bind(minimum_height=card.setter("height"))

            with card.canvas.before:
                Color(*PANEL)
                background = RoundedRectangle(
                    pos=card.pos,
                    size=card.size,
                    radius=[dp(11)]
                )

            card.bind(
                pos=lambda w, p, bg=background: setattr(bg, "pos", p),
                size=lambda w, s, bg=background: setattr(bg, "size", s)
            )

            # Move title
            add_text(
                card,
                f"[b]Move {move_number} · {side}[/b]",
                size=14,
                height=27,
                markup=True
            )

            # Classification
            badge_color = class_colors.get(
                classification, MUTED
            )
            add_text(
                card,
                f"[b]{classification.upper()}[/b]",
                color=badge_color,
                size=12,
                height=24,
                markup=True
            )

            # Played move
            add_text(
                card,
                f"PLAYED MOVE     {san}",
                size=14,
                height=30
            )

            # Best alternative
            add_text(
                card,
                f"ENGINE'S BEST   {best}",
                color=(0.45, 0.82, 0.65, 1),
                size=13,
                height=28
            )

            # CPL and evaluation
            add_text(
                card,
                f"Centipawn loss: {loss} cp",
                color=MUTED,
                size=12
            )

            try:
                eval_text = f"{float(evaluation):+.2f}"
            except (ValueError, TypeError):
                eval_text = str(evaluation)

            add_text(
                card,
                f"Position evaluation: {eval_text}",
                color=TEXT,
                size=12
            )

            content.add_widget(card)

        scroll = ScrollView(
            do_scroll_x=False,
            do_scroll_y=True,
            bar_width=dp(4)
        )
        scroll.add_widget(content)

        popup = Popup(
            title="Chess Game Review",
            content=scroll,
            size_hint=(0.96, 0.88),
            auto_dismiss=True
        )
        popup.open()

    def notify(self, message):
        popup = Popup(title="Chess Review Lab", content=Label(text=str(message), color=TEXT),
                      size_hint=(0.88, None), height=dp(130), auto_dismiss=True)
        popup.open()
        Clock.schedule_once(lambda _dt: popup.dismiss(), 2.5)


if __name__ == "__main__":
    ChessReviewApp().run()
