"""Image-based 2D chessboard widgets."""
import chess
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.graphics import Color, Line, Triangle, InstructionGroup
import math
BG = (0.045, 0.060, 0.078, 1)
PANEL = (0.10, 0.13, 0.16, 1)
LIGHT = (0.91, 0.87, 0.77, 1)
DARK = (0.30, 0.46, 0.39, 1)
SELECTED = (0.91, 0.72, 0.24, 1)
TARGET = (0.48, 0.67, 0.42, 1)
LAST = (0.67, 0.66, 0.34, 1)
TEXT = (0.94, 0.95, 0.93, 1)
MUTED = (0.66, 0.71, 0.73, 1)
class PieceSquare(Button):
    square = NumericProperty(0)

    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        self.text = ""
        self.background_normal = ""
        self.background_down = ""
        self.border = (0, 0, 0, 0)
        self.piece_image = Image(allow_stretch=True, keep_ratio=True)
        self.add_widget(self.piece_image)
        self.bind(pos=self._layout_image, size=self._layout_image)

    def _layout_image(self, *_):
        self.piece_image.pos = self.pos
        self.piece_image.size = self.size

    def set_piece(self, piece):
        if piece is None:
            self.piece_image.texture = None
            self.piece_image.opacity = 0
            return
        texture = self.app.piece_texture(piece)
        self.piece_image.texture = texture
        self.piece_image.opacity = 1


class ChessBoard(GridLayout):
    def __init__(self, app, **kwargs):
        super().__init__(cols=8, rows=8, spacing=dp(1), size_hint=(1, None), **kwargs)
        self.app = app
        self.cells = []
        self.best_move = None

        self.arrow_group = InstructionGroup()
        self.canvas.after.add(self.arrow_group)
        self.bind(width=self._fit_height)
        for row in range(8):
            for col in range(8):
                square = chess.square(col, 7 - row)
                cell = PieceSquare(app, square=square)
                cell.bind(on_release=lambda _btn, sq=square: app.tap_square(sq))
                self.add_widget(cell)
                self.cells.append(cell)
        self._fit_height()

    def _fit_height(self, *_):
        self.height = self.width

    def set_best_move(self, uci_move):
        """Display Stockfish's recommended move as a green arrow."""
        self.best_move = None
    
        if uci_move:
            try:
                self.best_move = chess.Move.from_uci(uci_move)
            except ValueError:
                self.best_move = None
    
        self._draw_best_move()
    
    
    def _draw_best_move(self):
        self.arrow_group.clear()
    
        if self.best_move is None:
            return
    
        start = self.cells[
            (7 - chess.square_rank(self.best_move.from_square)) * 8
            + chess.square_file(self.best_move.from_square)
        ]
    
        end = self.cells[
            (7 - chess.square_rank(self.best_move.to_square)) * 8
            + chess.square_file(self.best_move.to_square)
        ]
    
        x1 = start.x + start.width / 2
        y1 = start.y + start.height / 2
        x2 = end.x + end.width / 2
        y2 = end.y + end.height / 2
    
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)
    
        if length == 0:
            return
    
        ux = dx / length
        uy = dy / length
    
        head_length = min(start.width * 0.28, length * 0.35)
        head_width = head_length * 0.65
    
        base_x = x2 - ux * head_length
        base_y = y2 - uy * head_length
    
        px = -uy * head_width
        py = ux * head_width
    
        self.arrow_group.add(Color(0.15, 0.95, 0.30, 0.85))
    
        self.arrow_group.add(Line(
            points=[x1, y1, base_x, base_y],
            width=dp(4),
            cap="round"
        ))
    
        self.arrow_group.add(Triangle(points=[
            x2, y2,
            base_x + px, base_y + py,
            base_x - px, base_y - py
        ]))
    
    def refresh(self):
        board = self.app.board
        targets = set()
        if self.app.selected_square is not None:
            targets = {m.to_square for m in board.legal_moves
                       if m.from_square == self.app.selected_square}
        last = board.peek() if board.move_stack else None
        for row in range(8):
            for col in range(8):
                square = chess.square(col, 7 - row)
                cell = self.cells[row * 8 + col]
                if square == self.app.selected_square:
                    cell.background_color = SELECTED
                elif square in targets:
                    cell.background_color = TARGET
                elif last and square in (last.from_square, last.to_square):
                    cell.background_color = LAST
                else:
                    cell.background_color = LIGHT if (row + col) % 2 == 0 else DARK
                cell.set_piece(board.piece_at(square))
        self._draw_best_move()
                
