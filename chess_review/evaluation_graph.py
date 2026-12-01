"""White-perspective evaluation graph widget."""
from kivy.metrics import dp
from kivy.graphics import Color, Line
from kivy.uix.boxlayout import BoxLayout

class EvaluationGraph(BoxLayout):
    """Simple line graph; all evaluations are from White's perspective."""
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", size_hint_y=None, height=dp(118), **kwargs)
        self.values = []
        self.bind(pos=self._draw, size=self._draw)

    def set_values(self, values):
        self.values = list(values)
        self._draw()

    def _draw(self, *_):
        self.canvas.after.clear()
        if len(self.values) < 2 or self.width <= dp(20):
            return
        x0, y0 = self.x + dp(8), self.y + dp(9)
        width, height = self.width - dp(16), self.height - dp(18)
        low, high = -5.0, 5.0
        clipped = [max(low, min(high, float(v))) for v in self.values]
        with self.canvas.after:
            Color(0.35, 0.40, 0.42, 1)
            zero = y0 + height * 0.5
            Line(points=[x0, zero, x0 + width, zero], width=1)
            points = []
            for i, value in enumerate(clipped):
                x = x0 + width * i / max(1, len(clipped) - 1)
                y = y0 + height * (value - low) / (high - low)
                points.extend((x, y))
            Color(0.30, 0.82, 0.68, 1)
            Line(points=points, width=2.0)
