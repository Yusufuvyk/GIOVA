"""The Workbench sheet: blocks, their ports and the wires between them.

The canvas only draws a `pipeline.Graph` and edits it through the Graph's own
methods, so every rule (a wire's type must fit, no loops) is the engine's and
the sheet can never hold a pipeline the engine would refuse.

Mouse and touchpad: drag a block to move it; drag from a port to another to wire
them (the ports that would accept the wire light up). Drag on empty sheet moves it
(Shift + drag selects), or selects (Space or middle button + drag moves it), as
Settings → Interface chooses. Two-finger scroll (or the wheel) moves around; pinch,
Ctrl + wheel or the + / - keys zoom toward the mouse, easing to the new level. The
zoom bar in the lower left corner shows the level: 0 is 100 %, 1 the whole pipeline,
2 the selection. The sheet has no edge and no scroll bars, and a block or a wire
dragged to its edge moves it along.

Ctrl + A, C, X, V and D select, copy, cut, paste and duplicate blocks with the wires
among them, also from one tab to another; Delete removes the selection. Ctrl + Z goes
back through every edit, moves and settings included, and Ctrl + Y forward again.
"""
import json
import math
import time

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from ...pipeline import REGISTRY, block, graph as g
from ..icons import only
from ..theme import color

#: One colour per kind of data, on the ports and the wires that carry it: mid tones that read on the
#: dark and the light sheet alike, and no red - on GIOVA's sheet red only means an error.
TYPE_COLOURS = {g.RAW: "#5B8FD0", g.EPOCHS: "#3FA89A", g.SPECTRUM: "#D2A04A", g.FEATURES: "#9A7FD0",
                g.MODEL: "#8B97A8", g.SCORES: "#C07AA6", g.TF: "#C98A4E", g.ICA: "#6FA8C8",
                g.CONTRAST: "#7FAE5A", g.PHASE: "#B58BD6"}
TYPE_NAMES = {g.RAW: "recording", g.EPOCHS: "trials", g.SPECTRUM: "spectrum", g.FEATURES: "features",
              g.MODEL: "model", g.SCORES: "scores", g.TF: "time-frequency", g.ICA: "ICA components",
              g.CONTRAST: "windows compared", g.PHASE: "phase locking"}
#: The thin band along the top of a block, by its category (kept on top, as in v3, at the user's choice on
#: 31 October 2026): muted, so the block body stays neutral and the accent (selection) and the state colours
#: stand out. Machine learning's steps share one mauve
#: family; no red.
CATEGORY_COLOURS = {"Input": "#6E8FB5", "Preprocessing": "#5E9EA6", "Trials": "#7FA27A",
                    "Spectral": "#C49A5A", "Feature extraction": "#9A86C4", "Statistics": "#94A05E",
                    "Machine learning": "#B07A9E",
                    "Data augmentation": "#A98BAF", "Spatial filters": "#B0809A", "Riemannian geometry": "#9F7FB5",
                    "Scaling & selection": "#A88A9C", "Classifiers": "#B07A9E", "Evaluation": "#8B97A8"}
#: Each category's icon (icons.py), beside its name in the Blocks panel.
CATEGORY_ICONS = {"Input": "recording", "Preprocessing": "filter-wave", "Trials": "trials", "Spectral": "spectrum",
                  "Feature extraction": "features", "Statistics": "statistics", "Machine learning": "classifier",
                  "Data augmentation": "augmentation", "Spatial filters": "spatial-filter",
                  "Riemannian geometry": "riemann", "Scaling & selection": "sliders-horizontal",
                  "Classifiers": "classifier", "Evaluation": "evaluation"}
#: The category band's height.
STRIPE = 4
BLOCK_MIME = "application/x-eegstudio-block"
#: How copied blocks begin on the clipboard: they are text (`Graph.piece`, as JSON), so they can be mailed or
#: kept in a note too. Not a QMimeData made here: one still on the clipboard when the program ends crashes it.
PIECE_MARK = '{"giova_blocks": '
#: How many edits can be taken back, and within how many seconds changes to one setting count as one edit.
STEPS_BACK = 100
TYPING = 1.0

WIDTH = 176
HEADER = 26
ROW = 20
RADIUS = 6
PORT = 6
#: A card's height for placing pasted blocks: the tallest there is, with its result under it.
ROOM_BELOW = 130
#: How far the sheet zooms: 5 % shows a long pipeline whole in a small window, 400 % a block's words up close.
ZOOM_MIN, ZOOM_MAX = 0.05, 4.0
#: One wheel notch, one + / - key or one zoom button: this factor.
ZOOM_STEP = 1.15
#: The levels the zoom bar offers by name.
ZOOM_LEVELS = (0.5, 0.75, 1.0, 1.5, 2.0)
#: A zoom or a fit eases to where it goes over this long (ms); a pinch follows the fingers at once.
EASE_MS = 160
#: A block or a wire dragged within this many pixels of the sheet's edge moves the sheet along, faster the nearer.
EDGE = 32
#: What a plain drag on empty sheet does (Settings → Interface): move the sheet, or draw a selection box.
DRAG_PANS, DRAG_SELECTS = "pan", "select"
#: Blocks dragged by hand land on this grid, so a pipeline lines up without effort.
SNAP = 10
#: The sheet's dots: one every GRID, a stronger one every GRID * MAJOR.
GRID = 20
MAJOR = 5
#: Height of one row of dots as it is drawn (view pixels): room for the strong dot with its soft edge.
STRIP = 8


def only_shown(port, output):
    """True for a result no block takes (scores, a map, an ICA's components): it is looked at, not wired on."""
    return output and not any(set(port.types) & set(p.types) for kind in REGISTRY.values() for p in kind.inputs)


class PortItem(QtWidgets.QGraphicsEllipseItem):
    def __init__(self, node_item, port, output):
        super().__init__(-PORT, -PORT, 2 * PORT, 2 * PORT, node_item)
        self.node_item, self.port, self.output = node_item, port, output
        self.type = port.types[0]
        if output or len(port.types) == 1:
            self.setBrush(QtGui.QColor(TYPE_COLOURS[self.type]))
        else:
            # an input that takes several kinds of data: their colours side by side
            gradient = QtGui.QLinearGradient(-PORT, 0, PORT, 0)
            for k, kind in enumerate(port.types):
                gradient.setColorAt(k / len(port.types), QtGui.QColor(TYPE_COLOURS[kind]))
                gradient.setColorAt((k + 1) / len(port.types) - 1e-3, QtGui.QColor(TYPE_COLOURS[kind]))
            self.setBrush(QtGui.QBrush(gradient))
        self.setPen(QtGui.QPen(QtGui.QColor(color("block")), 1.5))
        self.setAcceptHoverEvents(True)
        self.setCursor(QtCore.Qt.CursorShape.CrossCursor)
        kinds = " or ".join(TYPE_NAMES[t] for t in port.types)
        self.setToolTip("{} - {}{}".format(port.label or port.name, kinds, " (optional)" if port.optional else ""))
        #: a ring, not a dot: nothing is wired from it
        self.only_shown = only_shown(port, output)
        if self.only_shown:
            self.setBrush(QtGui.QColor(color("block")))
            self.setPen(QtGui.QPen(QtGui.QColor(TYPE_COLOURS[self.type]), 1.8))
            self.setCursor(QtCore.Qt.CursorShape.ArrowCursor)
            self.setToolTip("{} - a result to look at: select the block to see it. No block takes it".format(
                port.label or port.name))
        self.wires = []

    @property
    def node_id(self):
        return self.node_item.node_id

    def accepts(self, other):
        """Could a wire join this port and `other`? Only the types are checked here."""
        if other.output == self.output or other.node_item is self.node_item:
            return False
        out, inp = (other, self) if other.output else (self, other)
        return out.type in inp.port.types

    def light(self, on):
        """Grow when a wire being drawn could end here."""
        self.setScale(1.6 if on else 1.0)

    def hoverEnterEvent(self, event):
        self.setScale(1.4)

    def hoverLeaveEvent(self, event):
        self.setScale(1.0)


class NodeItem(QtWidgets.QGraphicsObject):
    """One block: a card with its title, its main setting, ports and its latest result."""

    def __init__(self, canvas, node_id):
        super().__init__()
        self.canvas, self.node_id = canvas, node_id
        self.kind = block(self.node.type)
        self.state = ""          # "", "done", "error", "stale"; "running", "waiting" during a run
        self.result = ""         # one line under the card after a run
        self.message = ""        # the error, in the tooltip
        self.setFlags(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self.inputs = [PortItem(self, p, False) for p in self.kind.inputs]
        self.outputs = [PortItem(self, p, True) for p in self.kind.outputs]
        rows = max(len(self.inputs), len(self.outputs), 1)
        self.height = HEADER + 22 + rows * ROW
        for i, port in enumerate(self.inputs):
            port.setPos(0, HEADER + 22 + ROW * i + ROW / 2)
        for i, port in enumerate(self.outputs):
            port.setPos(WIDTH, HEADER + 22 + ROW * i + ROW / 2)
        self.setPos(*self.node.position)
        self.setZValue(1)
        # drawn once and reused while it moves: dragging stays smooth with many blocks
        self.setCacheMode(QtWidgets.QGraphicsItem.CacheMode.DeviceCoordinateCache)

    @property
    def node(self):
        return self.canvas.graph.nodes[self.node_id]

    def port(self, name, output):
        for item in (self.outputs if output else self.inputs):
            if item.port.name == name:
                return item
        raise KeyError(name)

    def boundingRect(self):
        return QtCore.QRectF(-PORT - 2, -2, WIDTH + 2 * PORT + 4, self.height + 22)

    def paint(self, painter, option, widget=None):
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        card = QtCore.QRectF(0, 0, WIDTH, self.height)
        border = {"error": color("bad"), "stale": color("stale"), "running": color("accent")}.get(
            self.state, color("block_border"))
        thick = self.isSelected() or self.state == "running"
        pen = QtGui.QPen(QtGui.QColor(color("accent") if self.isSelected() else border), 2.4 if thick else 1.2)
        painter.setPen(pen)
        painter.setBrush(QtGui.QColor(color("block")))
        painter.drawRoundedRect(card, RADIUS, RADIUS)
        outline = QtGui.QPainterPath()
        outline.addRoundedRect(card, RADIUS, RADIUS)
        stripe = QtGui.QPainterPath()
        stripe.addRect(QtCore.QRectF(0, 0, WIDTH, STRIPE))
        painter.fillPath(outline.intersected(stripe),
                         QtGui.QColor(CATEGORY_COLOURS.get(self.kind.category, color("dim"))))

        title = QtGui.QFont(painter.font())
        title.setBold(True)
        painter.setFont(title)
        painter.setPen(QtGui.QColor(color("text")))
        metrics = QtGui.QFontMetrics(title)
        name = metrics.elidedText(self.node.label or self.kind.title, QtCore.Qt.TextElideMode.ElideRight, WIDTH - 30)
        painter.drawText(QtCore.QRectF(10, 7, WIDTH - 30, 18), QtCore.Qt.AlignmentFlag.AlignVCenter, name)
        self._paint_state(painter)

        small = QtGui.QFont(painter.font())
        small.setBold(False)
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1))
        painter.setFont(small)
        metrics = QtGui.QFontMetrics(small)
        painter.setPen(QtGui.QColor(color("subtle")))
        summary = self.kind.short(self.canvas.graph.params(self.node_id))
        painter.drawText(QtCore.QRectF(10, HEADER, WIDTH - 20, 18), QtCore.Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(summary, QtCore.Qt.TextElideMode.ElideRight, WIDTH - 20))
        painter.setPen(QtGui.QColor(color("header_text")))
        half = WIDTH / 2 - 14
        for item in self.inputs:
            painter.drawText(QtCore.QRectF(12, item.y() - 9, half, 18), QtCore.Qt.AlignmentFlag.AlignVCenter,
                             metrics.elidedText(item.port.label or item.port.name,
                                                QtCore.Qt.TextElideMode.ElideRight, int(half)))
        for k, item in enumerate(self.outputs):
            text = item.port.label or item.port.name
            room = half
            if item.only_shown and k >= len(self.inputs):       # no input on this line: the whole width is free
                text, room = text + " · to look at", WIDTH - 24
            painter.drawText(QtCore.QRectF(WIDTH - 12 - room, item.y() - 9, room, 18),
                             QtCore.Qt.AlignmentFlag.AlignVCenter | QtCore.Qt.AlignmentFlag.AlignRight,
                             metrics.elidedText(text, QtCore.Qt.TextElideMode.ElideRight, int(room)))
        if self.result or self.message:
            painter.setPen(QtGui.QColor({"error": color("bad"), "stale": color("stale"),
                                         "running": color("accent")}.get(self.state, color("good"))))
            text = self.message if self.state == "error" else self.result
            painter.drawText(QtCore.QRectF(0, self.height + 2, WIDTH, 18), QtCore.Qt.AlignmentFlag.AlignVCenter,
                             metrics.elidedText(text, QtCore.Qt.TextElideMode.ElideRight, WIDTH))

    def _paint_state(self, painter):
        colour = {"done": color("good"), "error": color("bad"), "stale": color("stale"),
                  "running": color("accent")}.get(self.state)
        if colour:
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(colour))
            painter.drawEllipse(QtCore.QPointF(WIDTH - 13, 16), 4.5, 4.5)

    def set_state(self, state, result="", message=""):
        """"done", "error", "stale"; during a run "running" (the block being computed: drawn in the accent
        colour) and "waiting" (still to come in this run: faint); "" nothing to say."""
        if (state, result, message) == (self.state, self.result, self.message):
            return
        self.state, self.result, self.message = state, result, message
        self.setToolTip(message or result)
        self.setOpacity(0.45 if state == "waiting" else 1.0)
        self.update()

    def itemChange(self, change, value):
        if change == QtWidgets.QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.canvas.snapping:
            return QtCore.QPointF(round(value.x() / SNAP) * SNAP, round(value.y() / SNAP) * SNAP)
        if change == QtWidgets.QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for port in self.inputs + self.outputs:
                for wire in port.wires:
                    wire.reroute()
            self.node.position = (round(self.pos().x(), 1), round(self.pos().y(), 1))
            self.canvas.dragged = True
        return super().itemChange(change, value)


class WireItem(QtWidgets.QGraphicsPathItem):
    def __init__(self, source, target):
        super().__init__()
        self.source, self.target = source, target
        self.setFlags(QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self.colour = QtGui.QColor(TYPE_COLOURS[source.type])
        source.wires.append(self)
        target.wires.append(self)
        self.reroute()

    def reroute(self):
        a, b = self.source.scenePos(), self.target.scenePos()
        above, below = self.source.node_item, self.target.node_item
        room = below.pos().y() - (above.pos().y() + above.height + 22)      # 22: the result under a card
        if b.x() < a.x() and room >= 10:
            # on to a line below: around the cards, through the gap over the target's line
            lane = below.pos().y() - min(16 + 7 * below.inputs.index(self.target), room - 4)
            self.setPath(around(a, b, lane))
        else:
            self.setPath(curve(a, b))

    def paint(self, painter, option, widget=None):
        pen = QtGui.QPen(self.colour, 3.2 if self.isSelected() else 2.0)
        if self.isSelected():
            pen.setColor(QtGui.QColor(color("accent")))
        self.setPen(pen)
        option.state &= ~QtWidgets.QStyle.StateFlag.State_Selected      # no dotted box
        super().paint(painter, option, widget)

    def shape(self):
        stroker = QtGui.QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(self.path())

    def detach(self):
        for port in (self.source, self.target):
            if self in port.wires:
                port.wires.remove(self)


def curve(a, b):
    path = QtGui.QPainterPath(a)
    bend = max(40.0, abs(b.x() - a.x()) / 2)
    path.cubicTo(QtCore.QPointF(a.x() + bend, a.y()), QtCore.QPointF(b.x() - bend, b.y()), b)
    return path


def around(a, b, lane, aside=22.0, radius=10.0):
    """A wire back to the left: out of `a`, down beside its card, along the height `lane`, down and into `b`."""
    corners = [a, QtCore.QPointF(a.x() + aside, a.y()), QtCore.QPointF(a.x() + aside, lane),
               QtCore.QPointF(b.x() - aside, lane), QtCore.QPointF(b.x() - aside, b.y()), b]
    path = QtGui.QPainterPath(a)
    for before, corner, after in zip(corners, corners[1:], corners[2:]):
        for other, draw in ((before, path.lineTo), (after, lambda p, c=corner: path.quadTo(c, p))):
            way = other - corner
            length = math.hypot(way.x(), way.y())
            # rounded, by at most half of what lies between two corners
            draw(corner + way * (min(radius, length / 2) / length if length else 0.0))
    path.lineTo(b)
    return path


def _blocks(count):
    return "{} block{}".format(count, "" if count == 1 else "s")


def add_view_actions(menu, canvas):
    """The levels and views a sheet can be shown at, with their keys: the zoom bar's menu and the sheet's own."""
    for level in ZOOM_LEVELS:
        menu.addAction("{:.0f} %{}".format(level * 100, "\t0" if level == 1.0 else ""),
                       lambda _c=False, z=level: canvas.zoom_to(z))
    menu.addSeparator()
    menu.addAction("The whole pipeline\t1", lambda: canvas.fit(smooth=True))
    menu.addAction("The selected blocks\t2", canvas.zoom_to_selection)
    menu.addSeparator()
    menu.addAction("Tidy up the blocks\tT", canvas.tidy).setEnabled(len(canvas.cards) > 1)


class ZoomBar(QtWidgets.QFrame):
    """The sheet's view controls in its lower left corner: zoom out, the level (a menu of levels, and of the
    whole pipeline or the selection), zoom in, and the whole pipeline: these change what is seen, never the
    pipeline. Tidy up places the blocks anew."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.setObjectName("zoombar")
        self.setStyleSheet("#zoombar {{ background: {}; border: 1px solid {}; border-radius: 6px; }}"
                           .format(color("card"), color("line")))
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(0)
        smaller = only(QtWidgets.QToolButton(), "minus", "Zoom out", "-", size=16)
        smaller.clicked.connect(lambda: canvas.zoom(1 / ZOOM_STEP))
        self.level = QtWidgets.QToolButton()
        self.level.setToolTip("Zoom level: click for 50-200 %, the whole pipeline or the selected blocks. Keys 0: "
                              "100 %, 1: the whole pipeline, 2: the selected blocks; Ctrl + wheel or a pinch zooms "
                              "toward the mouse")
        self.level.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(self.level)
        add_view_actions(menu, canvas)
        self.level.setMenu(menu)
        # the number itself opens the menu (its tooltip says so): no arrow beside it
        self.level.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0px; }")
        # wide enough for the widest level, so the bar does not jump as the number changes
        self.level.setMinimumWidth(self.level.fontMetrics().horizontalAdvance("400 %") + 18)
        larger = only(QtWidgets.QToolButton(), "plus", "Zoom in", "+", size=16)
        larger.clicked.connect(lambda: canvas.zoom(ZOOM_STEP))
        whole = only(QtWidgets.QToolButton(), "scan", "The whole pipeline", "1", size=16)
        whole.clicked.connect(lambda: canvas.fit(smooth=True))
        tidy = only(QtWidgets.QToolButton(), "layout-grid", "Tidy up", "T", size=16,
                    more="The blocks (or the two or more selected) in lines that fit the window. Ctrl+Z puts them back")
        tidy.clicked.connect(lambda: canvas.tidy())
        for button in (smaller, self.level, larger, whole, tidy):
            row.addWidget(button)
        canvas.zoom_changed.connect(self.show_level)
        self.show_level(1.0)

    def show_level(self, level):
        self.level.setText("{:.0f} %".format(level * 100))


class Canvas(QtWidgets.QGraphicsView):
    """Shows one Graph and edits it. `changed` fires on every edit the pipeline would notice."""

    selection = QtCore.Signal(object)     # node id or None
    changed = QtCore.Signal()             # structure or parameters
    message = QtCore.Signal(str)
    run_to = QtCore.Signal(str)           # "run up to this block", from its menu
    help_for = QtCore.Signal(str)         # a block type whose Help page is asked for, from its menu
    moved = QtCore.Signal()               # blocks were dragged to new places
    released = QtCore.Signal()            # the mouse button is up again
    zoom_changed = QtCore.Signal(float)   # the level the sheet is drawn at, 1.0 = 100 %

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setDragMode(QtWidgets.QGraphicsView.DragMode.RubberBandDrag)
        # The sheet has no edge (`_keep_room` grows it as the view moves) and no scroll bars: it is moved by
        # dragging, two fingers, the wheel or the keys, as a drawing program's canvas is.
        self.setSceneRect(QtCore.QRectF(-5000, -5000, 10000, 10000))
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # a zoom keeps the point under the mouse (or the view's centre) where it is: placed here, not by Qt
        self.setTransformationAnchor(QtWidgets.QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QtWidgets.QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QtWidgets.QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        # no background cache: Qt clears it on zoom but not on scroll, and shifts it by whole pixels while
        # the squares sit on fractional ones - stray, doubled lines and missing pieces when the sheet is
        # panned. A few hundred lines are drawn in no time.
        self.setCacheMode(QtWidgets.QGraphicsView.CacheModeFlag.CacheNone)
        self.setBackgroundBrush(QtGui.QColor(color("sheet")))
        self.setAcceptDrops(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.scene().selectionChanged.connect(self._selection_changed)
        self.graph = g.Graph()
        self.cards = {}
        #: the blocks and wires before each change, oldest first; those undone, latest last; as they are now
        self.past, self.future, self._now = [], [], self._state()
        #: (the setting the last change was to, when): typing a number is one step back, not one per digit
        self._latest = (None, 0.0)
        self._drag = None          # (port item, temporary path item) while a wire is drawn
        self._pan = None
        self._panned = False
        self._space = False
        #: the right button's press: [where on the sheet, the box it draws (a QRubberBand) once it is dragged]
        self._box = None
        #: the right button drew a box: its release must not open the menu; a menu asked for while it is down
        self._boxed, self._menu_asked = False, None
        self.dragged = False
        #: templates and files keep their own places; only hand-dragged blocks snap
        self.snapping = False
        #: True while the left button is down on the sheet
        self.pressing = False
        #: the level a zoom in progress goes to (the level itself once it is there)
        self._target = 1.0
        #: the running zoom or fit (a QVariantAnimation), else None
        self._easing = None
        #: [zoom level, x, y of the view's centre] the sheet was left at last session, shown once instead of Fit
        self.saved_view = None
        #: (view position, screen position, buttons, keys) of the latest move while a block or wire is dragged
        self._mouse = None
        self._edge = QtCore.QTimer(self)
        self._edge.setInterval(16)
        self._edge.timeout.connect(self._edge_step)
        self.zoom_bar = ZoomBar(self)

    # ---------------- building ----------------

    def set_graph(self, graph):
        self.graph = graph
        self._build()
        self.past, self.future, self._now, self._latest = [], [], self._state(), (None, 0.0)
        self.fit()

    def _build(self):
        """Every card and wire of the Graph, drawn anew."""
        self.scene().clear()
        self.cards = {}
        self._drag = None
        for node_id in self.graph.nodes:
            self._add_item(node_id)
        for wire in self.graph.wires:
            self._add_wire(wire)
        self.dragged = False

    def _add_item(self, node_id):
        self.snapping = False
        item = NodeItem(self, node_id)
        self.snapping = True
        self.scene().addItem(item)
        self.cards[node_id] = item
        return item

    def _add_wire(self, wire):
        source = self.cards[wire.source].port(wire.output, True)
        target = self.cards[wire.target].port(wire.input, False)
        item = WireItem(source, target)
        self.scene().addItem(item)
        return item

    def add_block(self, type_name, position=None, after=None):
        """Add a block. With `after` (a node id) it is placed to its right and wired to it when it fits."""
        kind = block(type_name)
        if position is None:
            if after is not None and after in self.cards:
                anchor = self.cards[after].pos()
                position = QtCore.QPointF(anchor.x() + WIDTH + 50, anchor.y())
                while any((item.pos() - position).manhattanLength() < 40 for item in self.cards.values()):
                    position += QtCore.QPointF(0, 120)
            else:
                position = self.mapToScene(self.viewport().rect().center()) - QtCore.QPointF(WIDTH / 2, 40)
        node_id = self.graph.add(type_name, position=(position.x(), position.y()))
        self._add_item(node_id)
        if after is not None and after in self.graph.nodes:
            out = block(self.graph.nodes[after].type).outputs
            for port in kind.inputs:
                if out and out[0].types[0] in port.types:
                    self.wire(after, out[0].name, node_id, port.name)
                    break
        self.select(node_id)
        self.changed.emit()
        return node_id

    def wire(self, source, output, target, input):
        """Wire two ports through the Graph; False and a message when it refuses."""
        try:
            self.graph.connect(source, output, target, input)
        except ValueError as exc:
            self.message.emit(str(exc))
            return False
        self._sync_wires()
        self.changed.emit()
        return True

    def _sync_wires(self):
        """Rebuild the wire items from the Graph: a new wire on an input replaces the old one."""
        for item in [i for i in self.scene().items() if isinstance(i, WireItem)]:
            item.detach()
            self.scene().removeItem(item)
        for wire in self.graph.wires:
            self._add_wire(wire)

    def delete_selected(self):
        nodes = [i.node_id for i in self.scene().selectedItems() if isinstance(i, NodeItem)]
        wires = [i for i in self.scene().selectedItems() if isinstance(i, WireItem)]
        if not nodes and not wires:
            return
        for wire in wires:
            self.graph.disconnect(wire.target.node_id, wire.target.port.name)
        for node_id in nodes:
            self.graph.remove(node_id)
            self.scene().removeItem(self.cards.pop(node_id))
        self._sync_wires()
        self.selection.emit(None)
        self.changed.emit()

    def refresh(self, node_id=None):
        """Redraw after a parameter or name changed."""
        for item in ([self.cards[node_id]] if node_id in self.cards else self.cards.values()):
            item.update()

    # ---------------- back and forward ----------------

    def _state(self):
        raw = self.graph.to_dict()
        return dict(nodes=json.loads(json.dumps(raw["nodes"])), wires=raw["wires"], views=raw.get("views", {}))

    @staticmethod
    def _one_setting(before, after):
        """(block, setting) when that is all that differs between two states, else None."""
        if before["wires"] != after["wires"] or len(before["nodes"]) != len(after["nodes"]):
            return None
        changed = [(a, b) for a, b in zip(before["nodes"], after["nodes"]) if a != b]
        if len(changed) != 1:
            return None
        a, b = changed[0]
        if {**a, "params": 0} != {**b, "params": 0}:
            return None
        names = [k for k in set(a["params"]) | set(b["params"]) if a["params"].get(k) != b["params"].get(k)]
        return (a["id"], names[0]) if len(names) == 1 else None

    def note_change(self):
        """The pipeline was edited: keep how it was, to come back to. Harmless when nothing differs."""
        state = self._state()
        if all(state[k] == self._now[k] for k in ("nodes", "wires")):
            return
        setting, now = self._one_setting(self._now, state), time.monotonic()
        if setting is None or setting != self._latest[0] or now - self._latest[1] > TYPING:
            self.past.append(self._now)
            del self.past[:-STEPS_BACK]
        self.future.clear()
        self._now, self._latest = state, (setting, now)

    def undo(self):
        return self._go(self.past, self.future)

    def redo(self):
        return self._go(self.future, self.past)

    def _go(self, there, back):
        """To the latest state in `there`, the present one kept in `back`. The view stays where it is."""
        if not there or self.pressing or self._drag is not None:
            return False
        state = there.pop()
        back.append(self._now)
        # views are not edits: those in use stay, and a block that comes back brings its own
        old = g.Graph.from_dict(dict(version=g.VERSION, nodes=state["nodes"], wires=state["wires"],
                                     views={**state["views"], **self.graph.views}))
        chosen = self.selected_blocks()
        self.graph.nodes, self.graph.wires, self.graph.views = old.nodes, old.wires, old.views
        self._now, self._latest = self._state(), (None, 0.0)
        self._build()
        self.select_blocks(chosen)
        self.changed.emit()
        self.selection.emit(self.selected())
        return True

    # ---------------- several blocks at once ----------------

    def tidy(self):
        """The blocks in lines that fit the window, in the pipeline's order; with two or more selected, only those,
        from where the upper left one stands. One edit: Ctrl+Z puts them back. False when nothing moved."""
        chosen = self.selected_blocks()
        some = 1 < len(chosen) < len(self.graph.nodes)
        if not some:
            chosen = list(self.graph.nodes)
        if len(chosen) < 2 or self.pressing or self._drag is not None:
            return False
        whole = self.graph.to_dict()
        inside = set(chosen)
        part = g.Graph.from_dict(dict(
            version=g.VERSION, nodes=[n for n in whole["nodes"] if n["id"] in inside],
            wires=[w for w in whole["wires"] if w["source"] in inside and w["target"] in inside]))
        places = [self.graph.nodes[n].position for n in chosen]
        # as many side by side as the window shows at 90 %
        across = min(max(int(self.viewport().width() / (0.9 * (WIDTH + 44))), 4), 8)
        part.arrange(per_line=across, corner=(min(x for x, _ in places), min(y for _, y in places)))
        moved = [n for n in chosen if tuple(part.nodes[n].position) != tuple(self.graph.nodes[n].position)]
        if moved:
            self.snapping = False
            for node_id in moved:
                self.cards[node_id].setPos(*part.nodes[node_id].position)
            self.snapping = True
            self.dragged = False
            self.moved.emit()
        if not some:
            self.fit(smooth=True)
        return bool(moved)

    def selected_blocks(self):
        """The selected blocks' ids, in the pipeline's order."""
        return [n for n in self.graph.nodes if n in self.cards and self.cards[n].isSelected()]

    def select_blocks(self, node_ids):
        self.scene().blockSignals(True)          # one word about it, not one per block
        self.scene().clearSelection()
        for node_id in node_ids:
            if node_id in self.cards:
                self.cards[node_id].setSelected(True)
        self.scene().blockSignals(False)
        self._selection_changed()

    def select_all(self):
        self.select_blocks(list(self.graph.nodes))

    def copy_selected(self):
        """The selected blocks onto the clipboard, with the wires among them; how many."""
        chosen = self.selected_blocks()
        if chosen:
            QtWidgets.QApplication.clipboard().setText(
                PIECE_MARK + json.dumps(self.graph.piece(chosen), ensure_ascii=False) + "}")
            self.message.emit("Copied {}".format(_blocks(len(chosen))))
        return len(chosen)

    def cut_selected(self):
        count = self.copy_selected()
        if count:
            self.delete_selected()
        return count

    @staticmethod
    def can_paste():
        return QtWidgets.QApplication.clipboard().text().lstrip().startswith(PIECE_MARK)

    def paste(self, at=None):
        """The blocks on the clipboard, from this sheet or another: under where they were or, when that is out of
        view, in the middle of it; `at` (a scene point) puts them there. The new blocks' ids."""
        if not self.can_paste():
            return []
        try:
            piece = json.loads(QtWidgets.QApplication.clipboard().text())["giova_blocks"]
            g.Graph().insert(piece, (0, 0))          # whether every block and wire is one this version knows
        except (ValueError, KeyError, TypeError) as exc:
            self.message.emit("Cannot paste: {}".format(exc))
            return []
        return self._insert(piece, at)

    def duplicate_selected(self):
        return self._insert(self.graph.piece(self.selected_blocks()))

    def _insert(self, piece, at=None):
        places = [QtCore.QPointF(*n["position"]) for n in piece["nodes"]]
        if not places:
            return []
        area = QtCore.QRectF(places[0], QtCore.QSizeF(WIDTH, ROOM_BELOW))
        for place in places[1:]:
            area = area.united(QtCore.QRectF(place, QtCore.QSizeF(WIDTH, ROOM_BELOW)))
        seen = self.mapToScene(self.viewport().rect()).boundingRect()
        if at is not None:
            shift = at - area.topLeft()
        elif seen.intersects(area):
            shift = QtCore.QPointF(0, area.height())
        else:
            shift = seen.center() - area.center()
        # further down until they cover no block that is there: a copied pipeline stands under the first
        taken = [QtCore.QRectF(card.pos(), QtCore.QSizeF(WIDTH, ROOM_BELOW)) for card in self.cards.values()]
        while any(there.intersects(QtCore.QRectF(place + shift, QtCore.QSizeF(WIDTH, ROOM_BELOW)))
                  for there in taken for place in places):
            shift += QtCore.QPointF(0, 30)
        added = self.graph.insert(piece, (shift.x(), shift.y()))
        for node_id in added:
            self._add_item(node_id)
        self._sync_wires()
        self.select_blocks(added)
        self.changed.emit()
        if not seen.contains(area.translated(shift)):         # never closer than it was
            self.show_area(area.translated(shift).united(area) if seen.intersects(area) else area.translated(shift),
                           largest=min(1.0, self.zoom_level))
        return added

    # ---------------- selection and view ----------------

    def selected(self):
        nodes = [i.node_id for i in self.scene().selectedItems() if isinstance(i, NodeItem)]
        return nodes[0] if len(nodes) == 1 else None

    def select(self, node_id):
        self.scene().clearSelection()
        if node_id in self.cards:
            self.cards[node_id].setSelected(True)

    def _selection_changed(self):
        self.selection.emit(self.selected())

    # ---------------- moving and zooming ----------------

    @property
    def zoom_level(self):
        """The scale the sheet is drawn at: 1.0 is 100 %."""
        return self.transform().m11()

    def _keep_room(self):
        """The sheet reaches well past the view and every block, so no move ever meets its edge."""
        visible = self.mapToScene(self.viewport().rect()).boundingRect()
        room = 3 * max(visible.width(), visible.height(), 1.0)
        wanted = visible.adjusted(-room, -room, room, room)
        if self.cards:
            wanted = wanted.united(self.scene().itemsBoundingRect())
        if not self.sceneRect().contains(wanted):
            self.setSceneRect(self.sceneRect().united(wanted))

    def scroll_by(self, dx, dy):
        """Move what is seen by (dx, dy) pixels: positive shows more of what lies right and below."""
        self._keep_room()
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        horizontal.setValue(horizontal.value() + round(dx))
        vertical.setValue(vertical.value() + round(dy))

    def _centre(self):
        return QtCore.QPointF(self.viewport().rect().center())

    def _to_scene(self, view_point):
        return self.viewportTransform().inverted()[0].map(QtCore.QPointF(view_point))

    def zoom(self, factor, anchor=None):
        """Zoom by `factor` toward `anchor`, a point in the view (default its centre). Steps taken while one is
        still easing add up."""
        self.zoom_to(self._target * factor, anchor)

    def zoom_to(self, level, anchor=None, smooth=True):
        """Draw at `level` (1.0 = 100 %, kept within ZOOM_MIN..ZOOM_MAX), the point at `anchor` staying put."""
        anchor = QtCore.QPointF(anchor) if anchor is not None else self._centre()
        self._ease(level, anchor, self._to_scene(anchor), smooth)

    def show_area(self, rect, largest=1.0, smooth=True):
        """`rect` (on the sheet) whole and centred, drawn no larger than `largest`."""
        view = self.viewport().rect()
        level = min(view.width() / max(rect.width(), 1.0), view.height() / max(rect.height(), 1.0), largest)
        self._ease(level, self._centre(), rect.center(), smooth)

    def fit(self, smooth=False):
        """The whole pipeline in view and centred, never drawn larger than 100 %."""
        if not self.cards:
            self._ease(1.0, self._centre(), QtCore.QPointF(0, 0), smooth)
            return
        self.show_area(self.scene().itemsBoundingRect().adjusted(-40, -40, 40, 40), 1.0, smooth)

    def zoom_to_selection(self, smooth=True):
        """The selected blocks whole and centred (at most 150 %); with none selected, the whole pipeline."""
        chosen = [item for item in self.scene().selectedItems() if isinstance(item, NodeItem)]
        if not chosen:
            self.fit(smooth)
            return
        box = chosen[0].sceneBoundingRect()
        for item in chosen[1:]:
            box = box.united(item.sceneBoundingRect())
        self.show_area(box.adjusted(-40, -40, 40, 40), 1.5, smooth)

    def first_view(self):
        """Where a sheet starts once it has a size: as it was left last session, else the whole pipeline."""
        saved, self.saved_view = self.saved_view, None
        try:
            level, x, y = (float(v) for v in saved)
        except (TypeError, ValueError):
            self.fit()
            return
        self._ease(level, self._centre(), QtCore.QPointF(x, y), smooth=False)

    def view_state(self):
        """[zoom level, x, y of the view's centre on the sheet], kept with the sheet for the next session."""
        centre = self._to_scene(self._centre())
        return [round(self.zoom_level, 4), round(centre.x(), 1), round(centre.y(), 1)]

    def _ease(self, level, anchor, point, smooth):
        """Draw at `level` with the sheet's `point` at the view's `anchor`: at once, or easing there."""
        level = min(max(float(level), ZOOM_MIN), ZOOM_MAX)
        self._target = level
        self._stop_easing()
        if not smooth or EASE_MS <= 0 or not self.isVisible():
            self._place(level, anchor, point)
            return
        start_level, start_point = self.zoom_level, self._to_scene(anchor)
        animation = QtCore.QVariantAnimation(self)
        animation.setDuration(EASE_MS)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        animation.target = (level, anchor, point)

        def step(t):
            # the scale moves by equal ratios, so zooming in and back out feel alike
            self._place(start_level * (level / start_level) ** float(t), anchor,
                        start_point + (point - start_point) * float(t))
        animation.valueChanged.connect(step)
        animation.finished.connect(self.settle)
        self._easing = animation
        animation.start()

    def _stop_easing(self):
        if self._easing is not None:
            animation, self._easing = self._easing, None
            animation.stop()
            animation.deleteLater()
            return animation.target
        return None

    def settle(self):
        """A zoom or fit still easing goes straight to where it was going (before the view is read)."""
        target = self._stop_easing()
        if target is not None:
            self._place(*target)

    def _place(self, level, anchor, point):
        self.setTransform(QtGui.QTransform.fromScale(level, level))
        here = self.viewportTransform().map(point)
        self.scroll_by(here.x() - anchor.x(), here.y() - anchor.y())
        self.zoom_changed.emit(self.zoom_level)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._keep_room()
        self._place_zoom_bar()

    def _place_zoom_bar(self):
        """In the sheet's lower left corner, over it."""
        self.zoom_bar.adjustSize()
        self.zoom_bar.move(12, self.height() - self.zoom_bar.height() - 12)
        self.zoom_bar.raise_()

    # ---------------- background ----------------

    def drawBackground(self, painter, rect):
        """Dotted paper (the user's choice, 31 October 2026): a dot every GRID, a stronger one every
        GRID * MAJOR. Each dot is placed on a whole screen pixel and drawn at the same size at every
        zoom, so it stays a crisp round dot instead of a smudge; zoomed far out only the strong ones stay."""
        painter.fillRect(rect, QtGui.QColor(color("sheet")))
        scale = self.transform().m11()
        step = GRID if scale * GRID >= 9 else GRID * MAJOR      # the fine dots crowd when zoomed far out
        if scale * step < 9:
            return
        left = int(rect.left()) - int(rect.left()) % step
        top = int(rect.top()) - int(rect.top()) % step
        # view pixels, whole numbers; the sheet is only scaled and moved, so a column's x is the same for every
        # dot in it and a row's y for every dot in that row
        columns = [(x, self.mapFromScene(QtCore.QPointF(x, top)).x())
                   for x in range(left, int(rect.right()) + 1, step)]
        rows = [(y, self.mapFromScene(QtCore.QPointF(left, y)).y())
                for y in range(top, int(rect.bottom()) + 1, step)]
        # One strip of dots per kind of row (with strong dots, without), stamped down the sheet: a dot at a time
        # was ten thousand painter calls a frame at 56 %, a quarter of a second, and the sheet stuttered as it
        # moved (5 November 2026).
        # At a scaling such as 150 % a view pixel is not a whole screen pixel: a strip is placed on a whole screen
        # pixel and carries the rest inside it, one strip per such remainder, so every dot lands where it did.
        ratio = painter.device().devicePixelRatioF()
        width = self.viewport().width()
        strips = {}
        painter.save()
        painter.resetTransform()                    # draw in the view's own pixels
        for y, view_y in rows:
            device_top = (view_y - STRIP // 2) * ratio
            whole = math.floor(device_top + 1e-6)
            key = (y % (GRID * MAJOR) == 0, round(device_top - whole, 4))
            if key not in strips:
                strips[key] = self._dot_strip(columns, key[0], key[1] / ratio, width, ratio)
            painter.drawPixmap(QtCore.QPointF(0, whole / ratio), strips[key])
        painter.restore()

    @staticmethod
    def _dot_strip(columns, strong_row, shift, width, ratio):
        """One row of the sheet's dots, `width` view pixels wide and STRIP high, its dots centred half a pixel
        below STRIP // 2 plus `shift` view pixels: strong where the row and the column are both on a
        GRID * MAJOR line."""
        strip = QtGui.QPixmap(max(1, math.ceil(width * ratio)), math.ceil((STRIP + 1) * ratio))
        strip.setDevicePixelRatio(ratio)
        strip.fill(QtCore.Qt.GlobalColor.transparent)
        fine, major = [], []
        for x, view_x in columns:
            strong = strong_row and x % (GRID * MAJOR) == 0
            (major if strong else fine).append(QtCore.QPointF(view_x + 0.5, STRIP // 2 + 0.5 + shift))
        painter = QtGui.QPainter(strip)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
        for points, colour, size in ((fine, color("sheet_line"), 1.8), (major, color("sheet_major"), 2.6)):
            pen = QtGui.QPen(QtGui.QColor(colour), size)
            pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)     # a round dot, not a square speck
            painter.setPen(pen)
            painter.drawPoints(points)
        painter.end()
        return strip

    def wheelEvent(self, event):
        """Ctrl + wheel (a touchpad's pinch arrives as that on Windows) zooms toward the mouse; scrolling moves
        the sheet."""
        if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            steps = event.angleDelta().y() / 120.0
            if steps:
                self.zoom(ZOOM_STEP ** steps, event.position())
        else:
            # a touchpad gives pixels where it can, a wheel 120 per notch: a notch moves 60 pixels
            delta = event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta() / 2
            dx, dy = delta.x(), delta.y()
            if event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier and not dx:
                dx, dy = dy, 0
            self.scroll_by(-int(dx), -int(dy))
        event.accept()

    def viewportEvent(self, event):
        # pinch on a touchpad that sends gestures (macOS, some Linux drivers): follows the fingers at once
        if event.type() == QtCore.QEvent.Type.NativeGesture and \
                event.gestureType() == QtCore.Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom_to(self._target * (1.0 + event.value()), event.position(), smooth=False)
            return True
        return super().viewportEvent(event)

    # ---------------- mouse: wires and panning ----------------

    def _port_at(self, view_pos):
        for item in self.items_at(view_pos):
            if isinstance(item, PortItem):
                return item
        return None

    def items_at(self, view_pos):
        # a little slack around the point, so a port is easy to hit
        area = QtCore.QRect(view_pos - QtCore.QPoint(5, 5), QtCore.QSize(11, 11))
        return self.items(area)

    @staticmethod
    def drag_mode():
        """What a plain drag on empty sheet does, as Settings → Interface says: DRAG_PANS or DRAG_SELECTS."""
        from ..preferences import setting
        return DRAG_SELECTS if setting("workbench/drag") == DRAG_SELECTS else DRAG_PANS

    def mousePressEvent(self, event):
        self.settle()
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            # its menu, or dragged a box that selects: Qt would clear the selection the menu is for
            self._end_box()
            self._boxed, self._menu_asked = False, None
            if self._pan is None and self._drag is None and not self.pressing:
                self._box = [self.mapToScene(event.position().toPoint()), None]
            event.accept()
            return
        left = event.button() == QtCore.Qt.MouseButton.LeftButton
        # empty sheet under a plain left press: move around, as a touchpad's click-and-drag would (unless a
        # plain drag selects, and Space or the middle button moves the sheet)
        empty = left and not (event.modifiers() & (QtCore.Qt.KeyboardModifier.ShiftModifier |
                                                   QtCore.Qt.KeyboardModifier.ControlModifier)) and \
            not self.items_at(event.position().toPoint()) and self.drag_mode() == DRAG_PANS
        if event.button() == QtCore.Qt.MouseButton.MiddleButton or (self._space and left) or empty:
            self._pan = event.position().toPoint()
            self._panned = False
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        port = self._port_at(event.position().toPoint()) if event.button() == QtCore.Qt.MouseButton.LeftButton else None
        if port is not None:
            if port.only_shown:
                self.select(port.node_id)
                self.message.emit("{} is a result to look at, beside the settings: no block takes it".format(
                    port.port.label or port.port.name))
            else:
                self.start_wire(port)
            event.accept()
            return
        self.pressing = event.button() == QtCore.Qt.MouseButton.LeftButton
        super().mousePressEvent(event)

    def _draw_box(self, event):
        """The right button dragged: a box, and the blocks and wires it touches selected (Ctrl: beside those
        selected before)."""
        start, band = self._box
        here = event.position().toPoint()
        corner = self.mapFromScene(start)              # on the sheet, so scrolling meanwhile does not shift it
        if band is None:
            if (here - corner).manhattanLength() < QtWidgets.QApplication.startDragDistance():
                return
            band = self._box[1] = QtWidgets.QRubberBand(QtWidgets.QRubberBand.Shape.Rectangle, self.viewport())
            self._boxed = True
        box = QtCore.QRect(corner, here).normalized()
        band.setGeometry(box)
        band.show()
        area = QtGui.QPainterPath()
        area.addPolygon(self.mapToScene(box))
        area.closeSubpath()
        add = event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier
        self.scene().setSelectionArea(
            area, QtCore.Qt.ItemSelectionOperation.AddToSelection if add else
            QtCore.Qt.ItemSelectionOperation.ReplaceSelection,
            QtCore.Qt.ItemSelectionMode.IntersectsItemShape, self.viewportTransform())

    def _end_box(self):
        if self._box is not None and self._box[1] is not None:
            self._box[1].hide()
            self._box[1].deleteLater()
        self._box = None

    def mouseMoveEvent(self, event):
        if self._box is not None:
            if event.buttons() & QtCore.Qt.MouseButton.RightButton:
                self._draw_box(event)
                return
            self._end_box()                            # the button was let go outside the window
        if self._pan is not None:
            delta = event.position().toPoint() - self._pan
            self._pan = event.position().toPoint()
            self._panned = self._panned or not delta.isNull()
            self.scroll_by(-delta.x(), -delta.y())
            return
        if self._drag is not None:
            self.drag_wire_to(self.mapToScene(event.position().toPoint()))
            self._watch_edge(event)
            return
        super().mouseMoveEvent(event)
        if self.pressing and self.scene().mouseGrabberItem() is not None:      # a block being dragged
            self._watch_edge(event)

    # ---------------- the sheet moves along under a drag at its edge ----------------

    def _edge_push(self, pos):
        """(dx, dy) pixels to move the sheet by in one step: toward the edges the mouse is near, faster the
        nearer; (0, 0) away from them."""
        rect = self.viewport().rect()

        def push(distance):
            return 0.0 if distance >= EDGE else 18.0 * (EDGE - max(distance, 0.0)) / EDGE
        return (push(rect.right() - pos.x()) - push(pos.x() - rect.left()),
                push(rect.bottom() - pos.y()) - push(pos.y() - rect.top()))

    def _watch_edge(self, event):
        self._mouse = (event.position(), event.globalPosition(), event.buttons(), event.modifiers())
        if any(self._edge_push(event.position())):
            if not self._edge.isActive():
                self._edge.start()
        else:
            self._edge.stop()

    def _edge_step(self):
        wire = self._drag is not None
        dragged = self.pressing and self.scene().mouseGrabberItem() is not None
        dx, dy = self._edge_push(self._mouse[0]) if self._mouse is not None else (0, 0)
        if not (wire or dragged) or not (dx or dy):
            self._edge.stop()
            return
        position, screen, buttons, keys = self._mouse
        self.scroll_by(dx, dy)
        if wire:
            self.drag_wire_to(self.mapToScene(position.toPoint()))
        else:
            # the mouse stays where it is while the sheet moves under it: the block follows the sheet's new
            # point under the mouse, as if the mouse had moved
            move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, position, screen,
                                     QtCore.Qt.MouseButton.NoButton, buttons, keys)
            QtWidgets.QGraphicsView.mouseMoveEvent(self, move)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.RightButton:
            self._end_box()
            asked, self._menu_asked = self._menu_asked, None
            event.accept()
            if asked is not None and not self._boxed:
                self.open_menu(*asked)
            return
        self._edge.stop()
        self._mouse = None
        if self._pan is not None:
            self._pan = None
            self.unsetCursor()
            if not self._panned and event.button() == QtCore.Qt.MouseButton.LeftButton:
                self.scene().clearSelection()          # a click on empty sheet still selects nothing
            if self._space:
                self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
            return
        if self._drag is not None:
            self.finish_wire(self._port_at(event.position().toPoint()))
            return
        super().mouseReleaseEvent(event)
        self.pressing = False
        if self.dragged:
            self.dragged = False
            self.moved.emit()
        self.released.emit()

    def start_wire(self, port):
        temporary = QtWidgets.QGraphicsPathItem()
        temporary.setPen(QtGui.QPen(QtGui.QColor(TYPE_COLOURS[port.type]), 2, QtCore.Qt.PenStyle.DashLine))
        temporary.setZValue(2)
        self.scene().addItem(temporary)
        self._drag = (port, temporary)
        for item in self.cards.values():
            for other in item.inputs + item.outputs:
                other.light(other.accepts(port))
        self.drag_wire_to(port.scenePos())

    def drag_wire_to(self, point):
        port, temporary = self._drag
        a, b = (port.scenePos(), point) if port.output else (point, port.scenePos())
        temporary.setPath(curve(a, b))

    def finish_wire(self, other):
        port, temporary = self._drag
        self._drag = None
        self.scene().removeItem(temporary)
        for item in self.cards.values():
            for each in item.inputs + item.outputs:
                each.light(False)
        if other is None or other is port:
            return False
        if other.output == port.output:
            self.message.emit("Join an output (right side) to an input (left side)")
            return False
        out, inp = (port, other) if port.output else (other, port)
        return self.wire(out.node_id, out.port.name, inp.node_id, inp.port.name)

    # ---------------- keys, menu, dropping blocks ----------------

    #: The keys every program has for these, and what they do here.
    EDIT_KEYS = ((QtGui.QKeySequence.StandardKey.Undo, "undo"), (QtGui.QKeySequence.StandardKey.Redo, "redo"),
                 (QtGui.QKeySequence.StandardKey.SelectAll, "select_all"),
                 (QtGui.QKeySequence.StandardKey.Copy, "copy_selected"),
                 (QtGui.QKeySequence.StandardKey.Cut, "cut_selected"),
                 (QtGui.QKeySequence.StandardKey.Paste, "paste"))

    def _edit_key(self, event):
        """The edit a key press asks for, or None."""
        control = QtCore.Qt.KeyboardModifier.ControlModifier
        if event.key() == QtCore.Qt.Key.Key_D and event.modifiers() == control:
            return "duplicate_selected"
        if event.key() == QtCore.Qt.Key.Key_Z and event.modifiers() == \
                control | QtCore.Qt.KeyboardModifier.ShiftModifier:
            return "redo"                                # beside Windows' own Ctrl+Y
        return next((name for key, name in self.EDIT_KEYS if event.matches(key)), None)

    def keyPressEvent(self, event):
        edit = self._edit_key(event)
        if edit is not None:
            getattr(self, edit)()
            event.accept()
        elif event.key() in (QtCore.Qt.Key.Key_Delete, QtCore.Qt.Key.Key_Backspace):
            self.delete_selected()
        elif event.key() == QtCore.Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = True
            self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
        elif event.key() in (QtCore.Qt.Key.Key_F, QtCore.Qt.Key.Key_1) and not event.modifiers():
            self.fit(smooth=True)
        elif event.key() == QtCore.Qt.Key.Key_0 and not event.modifiers():
            self.zoom_to(1.0)
        elif event.key() == QtCore.Qt.Key.Key_2 and not event.modifiers():
            self.zoom_to_selection()
        elif event.key() == QtCore.Qt.Key.Key_T and not event.modifiers():
            self.tidy()
        elif event.key() in (QtCore.Qt.Key.Key_Plus, QtCore.Qt.Key.Key_Equal):
            self.zoom(ZOOM_STEP)
        elif event.key() == QtCore.Qt.Key.Key_Minus:
            self.zoom(1 / ZOOM_STEP)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == QtCore.Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = False
            self.unsetCursor()
        else:
            super().keyReleaseEvent(event)

    def contextMenuEvent(self, event):
        """The right button's menu, unless it drew a box. Windows asks for it at the button's release, Linux at
        its press: there it waits for the release, when it is known whether the button was dragged."""
        event.accept()
        if event.reason() == QtGui.QContextMenuEvent.Reason.Mouse:
            if self._box is not None:
                self._menu_asked = (event.pos(), event.globalPos())
                return
            if self._boxed:
                self._boxed = False
                return
        self.open_menu(event.pos(), event.globalPos())

    def open_menu(self, view_pos, screen_pos):
        self.menu_at(view_pos).exec(screen_pos)

    def menu_at(self, view_pos):
        """The menu for what is at a point of the view: a block, or the selection it is part of; else the sheet."""
        node = next((i for i in self.items_at(view_pos) if isinstance(i, NodeItem)), None)
        menu = QtWidgets.QMenu(self)
        if node is not None:
            if not node.isSelected():
                self.select(node.node_id)
            count = len(self.selected_blocks())
            several = " " + _blocks(count) if count > 1 else ""
            menu.addAction("Run up to here", lambda: self.run_to.emit(node.node_id))
            menu.addAction("Help", lambda: self.help_for.emit(self.graph.nodes[node.node_id].type))
            menu.addSeparator()
            menu.addAction("Cut{}\tCtrl+X".format(several), self.cut_selected)
            menu.addAction("Copy{}\tCtrl+C".format(several), self.copy_selected)
            menu.addAction("Duplicate{}\tCtrl+D".format(several), self.duplicate_selected)
            menu.addSeparator()
            menu.addAction("Delete{}\tDel".format(several), self.delete_selected)
        else:
            point = self.mapToScene(view_pos)
            menu.addAction("Paste\tCtrl+V", lambda: self.paste(point)).setEnabled(self.can_paste())
            menu.addAction("Select all\tCtrl+A", self.select_all).setEnabled(bool(self.cards))
            menu.addSeparator()
            menu.addAction("Undo\tCtrl+Z", self.undo).setEnabled(bool(self.past))
            menu.addAction("Redo\tCtrl+Y", self.redo).setEnabled(bool(self.future))
            menu.addSeparator()
            add_view_actions(menu, self)
        return menu

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(BLOCK_MIME):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(BLOCK_MIME):
            return super().dropEvent(event)
        type_name = bytes(event.mimeData().data(BLOCK_MIME)).decode("utf-8")
        point = self.mapToScene(event.position().toPoint()) - QtCore.QPointF(WIDTH / 2, 20)
        self.add_block(type_name, point)
        event.acceptProposedAction()

    # ---------------- run results ----------------

    def show_states(self, states):
        """{node id: (state, result line, message)}; nodes not named are cleared."""
        for node_id, item in self.cards.items():
            item.set_state(*states.get(node_id, ("", "", "")))


class BlockPreview(QtWidgets.QWidget):
    """A block as it will look on the sheet, drawn under the Blocks list while the mouse is on one of its
    names: its category band, title, main setting and ports. Nothing is added to the sheet; a drag or a double
    click does that."""

    def __init__(self):
        super().__init__()
        self.kind = None
        self.setFixedHeight(HEADER + 22 + 4 * ROW + 16)
        self.setAccessibleName("Block preview")

    def set_block(self, type_name):
        kind = block(type_name) if type_name else None
        if kind is not self.kind:
            self.kind = kind
            self.update()

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        if self.kind is None:
            painter.setPen(QtGui.QColor(color("dim")))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, "Point at a block to see it")
            return
        kind = self.kind
        rows = max(len(kind.inputs), len(kind.outputs), 1)
        height = HEADER + 22 + rows * ROW
        scale = min(1.0, (self.width() - 2 * PORT - 8) / WIDTH, (self.height() - 8) / height)
        painter.translate((self.width() - WIDTH * scale) / 2, (self.height() - height * scale) / 2)
        painter.scale(scale, scale)
        card = QtCore.QRectF(0, 0, WIDTH, height)
        painter.setPen(QtGui.QPen(QtGui.QColor(color("block_border")), 1.2))
        painter.setBrush(QtGui.QColor(color("block")))
        painter.drawRoundedRect(card, RADIUS, RADIUS)
        outline = QtGui.QPainterPath()
        outline.addRoundedRect(card, RADIUS, RADIUS)
        stripe = QtGui.QPainterPath()
        stripe.addRect(QtCore.QRectF(0, 0, WIDTH, STRIPE))
        painter.fillPath(outline.intersected(stripe), QtGui.QColor(CATEGORY_COLOURS.get(kind.category, color("dim"))))
        title = QtGui.QFont(self.font())
        title.setBold(True)
        painter.setFont(title)
        painter.setPen(QtGui.QColor(color("text")))
        painter.drawText(QtCore.QRectF(10, 7, WIDTH - 20, 18), QtCore.Qt.AlignmentFlag.AlignVCenter,
                         QtGui.QFontMetrics(title).elidedText(kind.title, QtCore.Qt.TextElideMode.ElideRight,
                                                              WIDTH - 20))
        small = QtGui.QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1))
        painter.setFont(small)
        metrics = QtGui.QFontMetrics(small)
        painter.setPen(QtGui.QColor(color("subtle")))
        painter.drawText(QtCore.QRectF(10, HEADER, WIDTH - 20, 18), QtCore.Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(kind.short(kind.defaults()), QtCore.Qt.TextElideMode.ElideRight,
                                            WIDTH - 20))
        half = WIDTH / 2 - 14
        for output, ports in ((False, kind.inputs), (True, kind.outputs)):
            for i, port in enumerate(ports):
                y = HEADER + 22 + ROW * i + ROW / 2
                painter.setPen(QtGui.QPen(QtGui.QColor(color("block")), 1.5))
                painter.setBrush(QtGui.QColor(TYPE_COLOURS[port.types[0]]))
                painter.drawEllipse(QtCore.QPointF(WIDTH if output else 0, y), PORT, PORT)
                painter.setPen(QtGui.QColor(color("header_text")))
                where = (QtCore.QRectF(WIDTH / 2 + 2, y - 9, half, 18) if output
                         else QtCore.QRectF(12, y - 9, half, 18))
                align = QtCore.Qt.AlignmentFlag.AlignVCenter | (QtCore.Qt.AlignmentFlag.AlignRight if output
                                                                else QtCore.Qt.AlignmentFlag.AlignLeft)
                painter.drawText(where, align, metrics.elidedText(port.label or port.name,
                                                                  QtCore.Qt.TextElideMode.ElideRight, int(half)))
