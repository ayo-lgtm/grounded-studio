"""The project document. Everything that reaches the renderer passes through this check first."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Id = Annotated[str, StringConstraints(pattern=r"^[a-z]+_[a-z0-9]{1,40}$")]
Short = Annotated[str, StringConstraints(max_length=160)]
Line = Annotated[str, StringConstraints(max_length=400)]
Aspect = Literal["9:16", "1:1", "4:5", "16:9"]
Unit = Annotated[float, Field(ge=0, le=1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Zoom(Strict):
    at: float = Field(ge=0, le=600)
    hold: float = Field(ge=0.1, le=60)
    scale: float = Field(ge=1, le=4)
    x: Unit
    y: Unit


Half = Annotated[float, Field(ge=-0.5, le=0.5)]


class Move(Strict):
    at: float = Field(ge=0, le=60)
    x: float | None = Field(default=None, ge=-0.5, le=1.5)
    y: float | None = Field(default=None, ge=-0.5, le=1.5)
    size: float | None = Field(default=None, ge=0.02, le=2)
    rotate: float | None = Field(default=None, ge=-360, le=360)
    opacity: Unit | None = None


class Layer(Strict):
    """Something placed on top of a shot. Sizes and positions are fractions of the picture."""
    id: Id
    kind: Literal["text", "arrow", "box", "logo", "blur", "screen"]
    asset: Id | None = None  # the recording a screen layer plays
    trim_in: float = Field(default=0, ge=0, le=36000)
    text: Short = ""
    style: Literal["plate", "plain", "accent"] = "plate"
    color: Hex | None = None
    start: float = Field(default=0, ge=0, le=60)
    end: float | None = Field(default=None, ge=0.1, le=60)
    x: float = Field(default=0.5, ge=-0.5, le=1.5)
    y: float = Field(default=0.5, ge=-0.5, le=1.5)
    size: float = Field(default=0.5, ge=0.02, le=2)
    height: float = Field(default=0.1, ge=0.01, le=1)
    rotate: float = Field(default=0, ge=-360, le=360)
    opacity: Unit = 1
    enter: Literal["none", "fade", "rise", "pop"] = "fade"
    keys: list[Move] = Field(default_factory=list, max_length=12)
    shape: Literal["rect", "oval", "free"] = "rect"
    points: list[tuple[Half, Half]] = Field(default_factory=list, max_length=40)  # a drawn outline, as fractions of the layer's own width and height

    @model_validator(mode="after")
    def in_order(self) -> "Layer":
        if (self.shape == "free") != (len(self.points) >= 3) or (self.shape != "rect" and self.kind not in ("box", "blur")):
            raise ValueError("a drawn shape needs at least three points, and only boxes and blurs have shapes")
        if (self.kind == "screen") != bool(self.asset):
            raise ValueError("an app screen layer needs a video, and no other layer takes one")
        if self.end is not None and self.end <= self.start:
            raise ValueError("a layer must end after it starts")
        times = [k.at for k in self.keys]
        if times != sorted(times) or (times and times[0] < self.start):
            raise ValueError("a layer's moves must be in time order, after it appears")
        return self


class Cue(Strict):
    word: Annotated[str, StringConstraints(min_length=1, max_length=60, pattern=r"^\S+$")]
    start: float = Field(ge=0, le=60)
    end: float = Field(ge=0, le=60)


class CueEdit(Strict):
    """Caption words timed by hand. They apply only to the recording they were made for."""
    take: Annotated[str, StringConstraints(max_length=80)]
    words: list[Cue] = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def in_order(self) -> "CueEdit":
        last = 0.0
        for w in self.words:
            if w.start < last - 1e-6 or w.end <= w.start:
                raise ValueError("caption words must be in time order")
            last = w.start
        return self


class Bar(Strict):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    value: float = Field(ge=0, le=1e12, allow_inf_nan=False)


Prop = Literal["rack", "chair", "rice", "clock", "barbell", "bowl", "pot", "more"]


class Scene(Strict):
    type: Literal["kinetic", "character", "screen", "footage", "reveal", "endcard", "chart", "objects"]
    objects: list[Prop] = Field(default_factory=list, max_length=3)
    away: Prop | None = None
    early: bool = False
    asset: Id | None = None
    action: Literal["squat", "walk", "stir", "carry"] | None = None
    label: Short = ""
    text: Short = ""
    headline: Short = ""
    cta: Annotated[str, StringConstraints(max_length=40)] = ""
    disclaimer: Short = ""
    tone: Literal["dark", "light"] = "dark"
    emphasis: list[Short] = Field(default_factory=list, max_length=12)
    trim_in: float = Field(default=0, ge=0, le=36000)
    speed: float = Field(default=1, ge=0.25, le=4)
    focus: tuple[Unit, Unit] = (0.5, 0.5)
    closer: float = Field(default=1, ge=1, le=3)  # crops footage in around the focus, to make room beside a person
    zooms: list[Zoom] = Field(default_factory=list, max_length=12)
    volume: Unit = 0
    bars: list[Bar] = Field(default_factory=list, max_length=5)
    unit: Annotated[str, StringConstraints(max_length=8)] = ""

    @model_validator(mode="after")
    def needs_asset(self) -> "Scene":
        if self.type == "chart" and not (self.bars and self.text.strip()):
            raise ValueError("a chart needs its figures and where they come from")
        if self.type == "objects" and not self.objects:
            raise ValueError("choose at least one object for this shot")
        if self.type in {"screen", "footage"} and not self.asset:
            raise ValueError("choose a video for this shot")
        return self

    def compact(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True, exclude_defaults=True) | {"type": self.type}


class Shot(Strict):
    id: Id
    purpose: Short
    line: Line
    scene: Scene
    hold: float = Field(ge=0.5, le=60)
    locked: bool = False
    enter: Literal["cut", "wipe", "fade"] = "cut"
    leave: Literal["cut", "wipe", "fade"] = "cut"
    layers: list[Layer] = Field(default_factory=list, max_length=20)
    cues: CueEdit | None = None
    source: Annotated[str, StringConstraints(max_length=300)] = ""

    @model_validator(mode="after")
    def one_reader_each(self) -> "Shot":
        used = [a for a in (self.scene.asset, *(x.asset for x in self.layers)) if a]
        if len(set(used)) != len(used):
            raise ValueError("a shot can show each video once")
        return self


class Palette(Strict):
    ink: Hex
    paper: Hex
    muted: Hex
    accent: Hex


class Brand(Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
    name: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    font: Literal["archivo", "atkinson"]
    palette: Palette
    tagline: Short = ""
    descriptor: Short = ""
    message: Line = ""
    promise: Line = ""
    logo: dict[str, Any] | None = None
    pronounce: dict[Short, Short] = Field(default_factory=dict, max_length=60)
    facts: list[dict[str, str]] = Field(default_factory=list, max_length=40)
    offer: Short = ""
    disclaimer: Short = ""
    pain: Line = ""
    assumes: Line = ""
    reality: Line = ""
    openings: dict[Literal["demo", "human"], Line] = Field(default_factory=dict)
    audience: Short = ""
    banned: list[Short] = Field(default_factory=list, max_length=100)
    voice_note: Line = ""

    @field_validator("logo")
    @classmethod
    def logo_is_only_lines(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return v
        import re
        if set(v) == {"png"}:  # a picture the studio redrew itself, see brands.picture_logo
            if not isinstance(v["png"], str) or len(v["png"]) > 400_000 or not re.fullmatch(r"iVBORw0KGgo[A-Za-z0-9+/]+={0,2}", v["png"]):
                raise ValueError("unsupported logo")
            return v
        if set(v) != {"width", "strokes"} or not 0 < float(v["width"]) <= 50 or len(v["strokes"]) > 12:
            raise ValueError("unsupported logo")
        for s in v["strokes"]:
            if set(s) != {"color", "ops"} or not re.fullmatch(r"#[0-9a-fA-F]{6}", s["color"]) or len(s["ops"]) > 200:
                raise ValueError("unsupported logo")
            for op in s["ops"]:
                size = {"M": 3, "L": 3, "A": 6}.get(op[0])
                if size != len(op) or not all(isinstance(n, (int, float)) and abs(n) <= 1000 for n in op[1:]):
                    raise ValueError("unsupported logo")
        return v


class Hook(Strict):
    id: Id
    angle: Short
    line: Line
    pace: Short = ""
    why: Short = ""
    turn: Line = ""
    scene: Scene


class Voice(Strict):
    on: bool = True
    id: Annotated[str, StringConstraints(max_length=120)] = "auto"
    rate: int = Field(default=0, ge=-5, le=5)


class Music(Strict):
    mood: Literal["", "steady", "warm", "focused", "playful"] = "steady"
    db: float = Field(default=-7, ge=-30, le=0)
    seed: int = Field(default=7, ge=0, le=9999)


class Captions(Strict):
    on: bool = True
    size: float | None = Field(default=None, ge=36, le=120)
    y: float | None = Field(default=None, ge=0.15, le=0.9)


class Format(Strict):
    aspect: Aspect = "9:16"
    fps: Literal[24, 25, 30] = 30


class Brief(Strict):
    product: Short = ""
    audience: Short = ""
    pain: Line = ""
    assumes: Line = ""
    reality: Line = ""
    promise: Line = ""
    message: Line = ""
    offer: Short = ""
    cta: Annotated[str, StringConstraints(max_length=40)] = ""
    channel: Annotated[str, StringConstraints(max_length=40)] = "instagram_reels"
    duration: float = Field(default=25, ge=6, le=120)
    budget_usd: float = Field(default=0, ge=0, le=10000)
    asset_id: Id | None = None
    clip_id: Id | None = None
    facts: list[dict[str, str]] = Field(default_factory=list, max_length=20)


class HelperUse(Strict):
    """Which helper suggested changes the person accepted, so an export can say how it was made."""
    skill: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{2,40}$")]
    version: Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    input_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    changes: int = Field(ge=1, le=10_000)


class Document(Strict):
    schema_: Literal[1] = Field(default=1, alias="schema")
    kind: Literal["ad"] = "ad"
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    workspace: Literal["creative"] = "creative"
    brief: Brief
    brand: Brand
    hooks: list[Hook] = Field(min_length=1, max_length=12)
    hook_id: Id
    shots: list[Shot] = Field(min_length=1, max_length=60)
    voice: Voice
    music: Music
    captions: Captions
    format: Format
    motion_kind: Short
    notice: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""  # on screen for the whole film
    helpers: list[HelperUse] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def consistent(self) -> "Document":
        if len({s.id for s in self.shots}) != len(self.shots):
            raise ValueError("two shots share an id")
        if self.hook_id not in {h.id for h in self.hooks}:
            raise ValueError("the chosen opening does not exist")
        return self

    def assets(self) -> set[str]:
        return {a for s in self.shots for a in (s.scene.asset, *(x.asset for x in s.layers)) if a}


def clean(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and return the one canonical form, so equal projects hash equally."""
    doc = Document.model_validate(raw)
    out = doc.model_dump(by_alias=True, exclude_none=True)
    for part, model in ((out["shots"], doc.shots), (out["hooks"], doc.hooks)):
        for d, m in zip(part, model):
            d["scene"] = m.scene.compact()
    for d in out["hooks"]:
        if not d["turn"]:
            d.pop("turn")  # most openings have no reply, and projects saved before replies stay the same
    for d, s in zip(out["shots"], doc.shots):
        for name in ("layers", "cues"):
            d.pop(name, None)
        if s.layers:
            if len({x.id for x in s.layers}) != len(s.layers):
                raise ValueError("two layers share an id")
            d["layers"] = [x.model_dump(exclude_none=True, exclude_defaults=True) | {"id": x.id, "kind": x.kind} for x in s.layers]
        if s.cues:
            d["cues"] = s.cues.model_dump()
    if not doc.notice:
        out.pop("notice")
    if not doc.helpers:
        out.pop("helpers")
    if doc.brand.logo is None:
        out["brand"]["logo"] = None
    return out
