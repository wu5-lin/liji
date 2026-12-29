"""Portable particle settings and sample assignments, independent of Qt and images."""
from dataclasses import asdict, dataclass
import json
from math import isfinite

from liji_version import __version__

FORMAT = "liji-particle-template/1"
SUFFIX = ".lijit"
MAX_BYTES = 16384
SWITCHES = ("ws", "border", "invert", "adaptive")


@dataclass(frozen=True)
class ParticlePlan:
    min_d: float
    max_d: float
    offset: int
    ws: bool
    border: bool
    invert: bool
    adaptive: bool
    sensitivity: bool

    def __post_init__(self):
        if not (all(type(x) in (int, float) and isfinite(x) and round(x, 3) == x
                    for x in (self.min_d, self.max_d))
                and 0 <= self.min_d <= self.max_d <= 1_000_000 and self.max_d > 0
                and type(self.offset) is int and -255 <= self.offset <= 255
                and all(type(getattr(self, k)) is bool for k in (*SWITCHES, "sensitivity"))):
            raise ValueError("粒径或分割参数无效 / Invalid particle settings")

    def options(self):
        return dict(min_d=self.min_d, max_d=self.max_d, offset=0 if self.adaptive else self.offset,
                    invert=self.invert, adaptive=self.adaptive, watershed=self.ws, drop_border=self.border)

    @property
    def segmentation(self):
        return self.options()["offset"], self.invert, self.adaptive, self.ws

    def save(self, path):
        from project_store import atomic_write
        if path.suffix.lower() != SUFFIX:
            raise ValueError("模板扩展名须为 .lijit / Use .lijit for templates")
        raw = json.dumps(dict(format=FORMAT, version=__version__, parameters=asdict(self)),
                         allow_nan=False, indent=2).encode("utf8")
        atomic_write(path, raw)

    @classmethod
    def read(cls, path):
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        try:
            if len(raw) > MAX_BYTES:
                raise ValueError
            doc = json.loads(raw.decode("utf8"))
            if doc["format"] != FORMAT:
                raise ValueError
            return cls(**doc["parameters"])
        except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
            raise ValueError("模板格式或参数无效 / Invalid template or settings") from None


def groups_for(values, count):
    """An empty assignment disables comparison. Partial assignments are explicit exclusions."""
    if not isinstance(values, (tuple, list)) or len(values) not in (0, count):
        raise ValueError("分组与图片不匹配 / Group assignments do not match images")
    names = []
    for value in values:
        if not isinstance(value, str) or not value.isprintable() or len(value.strip()) > 64:
            raise ValueError("组名须为可打印文本，最多 64 字符 / Use up to 64 printable characters")
        names.append(value.strip())
    if not any(names):
        return ()
    if len(set(names) - {""}) < 2:
        raise ValueError("请指定至少两组或清空所有组名 / Assign at least two groups or clear all")
    if len(set(names) - {""}) > 40:
        raise ValueError("每张对比图最多支持 40 组 / Use up to 40 groups per chart")
    return tuple(names)


def csv_text(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
