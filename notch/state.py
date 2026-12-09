"""What the notch shows. Every data source (Spotify, weather, Claude hooks,
dictation) writes into NotchState, the window only reads it."""
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, Signal


@dataclass
class Track:
    title: str = ""
    artist: str = ""
    playing: bool = False
    art: object = None          # QImage or None
    art_color: str = "#C2410C"  # fallback square when no cover
    shuffle: int = 0              # 0 off, 1 shuffle, 2 Smart Shuffle
    repeat: int = 0             # 0 off, 1 one song, 2 whole list
    can_shuffle: bool = False
    can_repeat: bool = False


@dataclass
class City:
    name: str
    temp: str = "--"
    desc: str = ""
    icon: str = ""      # clear, partly, cloud, fog, rain, snow, storm
    day: bool = True


@dataclass
class Terminal:
    id: str
    area: str
    task: str
    status: str  # working, done, idle, needs
    seen: bool = False  # done terminals stay blue in the bubble until hovered
    size: int = 0       # chat size in tokens after the last reply, 0 if unknown (Dec 7)


@dataclass
class Data:
    track: Track = field(default_factory=Track)
    cities: list = field(default_factory=list)
    terminals: list = field(default_factory=list)
    session_pct: object = None   # Claude session limit used, 0 to 100, None if unknown
    usage: dict = field(default_factory=dict)   # reset (Unix s) and week (pct), None if unknown (Dec 8)
    volume: object = None        # Spotify volume 0 to 1, None if Spotify is not making sound
    asks: list = field(default_factory=list)   # open permission asks, oldest first
    dictating: bool = False
    locked: bool = False         # dictation locked on with Space
    caption: str = ""
    sound: dict = field(default_factory=dict)       # current, busy, failed output keys
    handoffs: list = field(default_factory=list)   # waiting blurbs, dicts from handoffs.py
    tokens: dict = field(default_factory=dict)     # all, month, week, goal from tokens.py (Dec 5)
    today: dict = field(default_factory=dict)      # Today card, from today.py (Dec 5)
    mails: list = field(default_factory=list)      # reply alerts from mail.py, newest first
    brain_armed: bool = False                      # next dictation goes to the Brain inbox
    reminders: dict = field(default_factory=dict)  # Reminders card, from reminders.py (Dec 6)
    later: dict = field(default_factory=dict)      # Later card, from later.py (Send later, Dec 6)
    mic_muted: bool = False                        # mic mute key has the mic off (Dec 8)
    shelf: list = field(default_factory=list)      # Shelf card items, from shelf.py (Dec 8)
    agenda: object = None                          # next calendar event, agenda.Event or None (Dec 8)


class NotchState(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.d = Data()

    def update(self, **kw):
        for k, v in kw.items():
            setattr(self.d, k, v)
        self.changed.emit()

    # helpers the window uses
    def working(self):
        return [t for t in self.d.terminals if t.status == "working"]

    def needs(self):
        return [t for t in self.d.terminals if t.status == "needs"]


def load_sample(state: NotchState):
    """Sample terminals and session % until the Claude hooks step. Song and
    weather are live now."""
    state.update(
        session_pct=42,
        terminals=[
            Terminal("a", "Work", "Updating the project plan template", "working"),
            Terminal("b", "Club", "Cutting the sponsor deck from 78 slides down to about 25", "working"),
            Terminal("c", "School", "Practice exam notes", "done"),
        ],
    )
