"""GIOVA's icons on Curator's buttons: the shapes GIOVA does not carry, and buttons that remember their icon.

An icon is drawn in the theme's colours once. What a button was given is kept on it as properties, so
look.repaint can draw it again when the window changes between dark and light.
"""
from eeg.ui import icons as giova
from eeg.ui.icons import icon

__all__ = ["icon", "only", "put", "set_icon"]

#: Lucide 0.468.0 shapes Curator needs beyond GIOVA's set (same licence, see eeg/ui/icons.py).
SHAPES = {
    'search': '<circle cx="11" cy="11" r="8" /> <path d="m21 21-4.3-4.3" />',
    'archive': ('<rect width="20" height="5" x="2" y="3" rx="1" /> <path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 '
                '2-2V8" /> <path d="M10 12h4" />'),
    'import': ('<path d="M12 3v12" /> <path d="m8 11 4 4 4-4" /> <path d="M8 5H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 '
               '2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-4" />'),
    'share': ('<path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8" /> <polyline points="16 6 12 2 8 6" /> '
              '<line x1="12" x2="12" y1="2" y2="15" />'),
    'trash-2': ('<path d="M3 6h18" /> <path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6" /> '
                '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2" />'),
    'pause': '<rect x="14" y="4" width="4" height="16" rx="1" /> <rect x="6" y="4" width="4" height="16" rx="1" />',
    'rewind': '<polygon points="11 19 2 12 11 5 11 19" /> <polygon points="22 19 13 12 22 5 22 19" />',
    'pencil': ('<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 '
               '.623.622l4.353-1.32a2 2 0 0 0 .83-.497z" /> <path d="m15 5 4 4" />'),
    'sticky-note': ('<path d="M16 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8Z" /> '
                    '<path d="M15 3v4a2 2 0 0 0 2 2h4" />'),
}
for _name, _shape in SHAPES.items():
    giova.SHAPES.setdefault(_name, _shape)          # GIOVA's own shape wins if it gets one of these names


def set_icon(button, name, role="", primary=False):
    """The icon `name` on `button`, in the theme colour `role` ("" the text's), remembered for a change of theme."""
    button.setProperty("curator_icon", name)
    button.setProperty("curator_icon_role", role)
    button.setProperty("curator_icon_primary", primary)
    button.setIcon(icon(name, primary, role or None))


def draw_again(button):
    """The button's icon in the theme as it is now."""
    name = button.property("curator_icon")
    if name:
        button.setIcon(icon(name, bool(button.property("curator_icon_primary")),
                            button.property("curator_icon_role") or None))


def only(button, name, title, shortcut="", more=""):
    """GIOVA's icon alone (icons.only), remembered."""
    giova.only(button, name, title, shortcut, more)
    set_icon(button, name)
    return button


def put(button, name, text=None, primary=False):
    """GIOVA's icon beside a label (icons.put), remembered; `primary` makes it the page's filled button."""
    giova.put(button, name, text, primary=primary)
    if primary:
        button.setProperty("primary", True)
    set_icon(button, name, primary=primary)
    return button
