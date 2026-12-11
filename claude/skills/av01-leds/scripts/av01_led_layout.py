#!/usr/bin/env python3
"""Generate AV01 slot LED segments (led.ctrl) from a compact strip layout description.

Usage:
  av01_led_layout.py LAYOUT.json --table
  av01_led_layout.py LAYOUT.json --fragment > slots_led_only.json
  av01_led_layout.py LAYOUT.json --config vmc_config.json -o vmc_config_with_leds.json

The layout describes columns of lockers (ids top-to-bottom) and strips with legs; each
leg is a contiguous segment range running up or down and lights one or more columns.
Lockers in a column share the leg proportionally to their heights (equal by default).
The existing config is never touched except for the `led` key of each listed slot.
"""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

DEFAULT_STRIP_LENGTH = 108
DEFAULT_TOP_BEND_TRIM = 0
DEFAULT_SEGMENT = 0
DEFAULT_PATTERN = "bounce"
DEFAULT_ON_COLOR = (180, 180, 180)
DEFAULT_OFF_COLOR = (50, 50, 50)
ALLOWED_PATTERNS = ("solid", "blink", "comet", "bounce")
SLOT_CONFIGURATION_KEY = "slot_configuration"
DEVICE_CONFIGURATION_KEY = "device_configuration"
LED_KEY = "led"
CTRL_KEY = "ctrl"


class Direction(StrEnum):
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True)
class Effect:
    pattern: str = DEFAULT_PATTERN
    on_color: tuple[int, int, int] = DEFAULT_ON_COLOR
    off_color: tuple[int, int, int] = DEFAULT_OFF_COLOR

    @classmethod
    def from_raw(cls, raw: dict[str, Any] | None) -> "Effect":
        raw = raw or {}
        pattern = raw.get("pattern", DEFAULT_PATTERN)
        if pattern not in ALLOWED_PATTERNS:
            raise LayoutError(f"pattern {pattern!r} not in {ALLOWED_PATTERNS}")
        return cls(
            pattern=pattern,
            on_color=tuple(raw.get("on_color", DEFAULT_ON_COLOR)),
            off_color=tuple(raw.get("off_color", DEFAULT_OFF_COLOR)),
        )


@dataclass(frozen=True)
class Column:
    number: int
    lockers: tuple[int, ...]
    heights: tuple[float, ...]

    @classmethod
    def from_raw(cls, number: int, raw: Any) -> "Column":
        if isinstance(raw, dict):
            lockers = _expand_lockers(raw["lockers"])
            heights = tuple(float(h) for h in raw.get("heights", [1] * len(lockers)))
        else:
            lockers = _expand_lockers(raw)
            heights = tuple(1.0 for _ in lockers)
        if len(heights) != len(lockers):
            raise LayoutError(
                f"column {number}: {len(heights)} heights for {len(lockers)} lockers"
            )
        return cls(number=number, lockers=lockers, heights=heights)


@dataclass(frozen=True)
class Leg:
    first: int
    last: int
    direction: Direction
    columns: tuple[int, ...]

    @property
    def length(self) -> int:
        return self.last - self.first + 1

    def index_from_top(self, offset_from_top: int) -> int:
        if self.direction is Direction.DOWN:
            return self.first + offset_from_top
        return self.last - offset_from_top


@dataclass(frozen=True)
class Strip:
    string: str
    segment: int
    legs: tuple[Leg, ...]


@dataclass(frozen=True)
class Layout:
    strip_length: int
    top_bend_trim: int
    effect: Effect
    columns: dict[int, Column]
    strips: tuple[Strip, ...]


@dataclass(frozen=True)
class SegmentRange:
    string: str
    segment: int
    start: int
    count: int

    @property
    def end(self) -> int:
        return self.start + self.count - 1

    def to_ctrl(self, effect: Effect) -> dict[str, Any]:
        return {
            "string": self.string,
            "segment": self.segment,
            "segment_start": self.start,
            "segment_count": self.count,
            "pattern": effect.pattern,
            "on_color": list(effect.on_color),
            "off_color": list(effect.off_color),
        }


@dataclass
class LockerSpan:
    offset_from_top: int
    count: int


@dataclass
class Assignment:
    by_locker: dict[int, list[SegmentRange]] = field(default_factory=dict)


class LayoutError(ValueError):
    pass


def _expand_lockers(raw: Any) -> tuple[int, ...]:
    if isinstance(raw, list) and len(raw) == 2 and all(isinstance(x, int) for x in raw):
        first, last = raw
        if last < first:
            raise LayoutError(f"locker range {raw} runs backwards")
        return tuple(range(first, last + 1))
    if isinstance(raw, list) and all(isinstance(x, int) for x in raw):
        return tuple(raw)
    raise LayoutError(
        f"lockers must be [first, last] or an explicit id list, got {raw!r}"
    )


def load_layout(path: Path) -> Layout:
    raw = json.loads(path.read_text())
    strip_length = int(raw.get("strip_length", DEFAULT_STRIP_LENGTH))
    top_bend_trim = int(raw.get("top_bend_trim", DEFAULT_TOP_BEND_TRIM))
    effect = Effect.from_raw(raw.get("effect"))
    columns = {
        int(number): Column.from_raw(int(number), spec)
        for number, spec in raw["columns"].items()
    }
    strips = tuple(_parse_strip(spec) for spec in raw["strips"])
    layout = Layout(strip_length, top_bend_trim, effect, columns, strips)
    _validate(layout)
    return layout


def _parse_strip(spec: dict[str, Any]) -> Strip:
    legs = tuple(
        Leg(
            first=int(leg["segments"][0]),
            last=int(leg["segments"][1]),
            direction=Direction(leg["direction"]),
            columns=tuple(int(c) for c in leg["columns"]),
        )
        for leg in spec["legs"]
    )
    return Strip(
        string=spec["string"],
        segment=int(spec.get("segment", DEFAULT_SEGMENT)),
        legs=legs,
    )


def _validate(layout: Layout) -> None:
    seen: dict[int, int] = {}
    for column in layout.columns.values():
        for locker in column.lockers:
            if locker in seen:
                raise LayoutError(
                    f"locker {locker} listed in columns {seen[locker]} and {column.number}"
                )
            seen[locker] = column.number
    lit: set[int] = set()
    for strip in layout.strips:
        used: set[int] = set()
        for leg in strip.legs:
            if leg.first < 0 or leg.last >= layout.strip_length or leg.last < leg.first:
                raise LayoutError(
                    f"strip {strip.string}: leg {leg.first}..{leg.last} outside 0..{layout.strip_length - 1}"
                )
            span = set(range(leg.first, leg.last + 1))
            if used & span:
                raise LayoutError(
                    f"strip {strip.string}: legs overlap at {sorted(used & span)[:5]}"
                )
            used |= span
            for number in leg.columns:
                if number not in layout.columns:
                    raise LayoutError(f"strip {strip.string}: unknown column {number}")
                lit.add(number)
    dark = sorted(set(layout.columns) - lit)
    if dark:
        raise LayoutError(f"columns {dark} are not lit by any leg")


def split_column(
    column: Column, leg_length: int, top_bend_trim: int
) -> list[LockerSpan]:
    total = sum(column.heights)
    bounds = [
        round(sum(column.heights[:i]) * leg_length / total)
        for i in range(len(column.lockers) + 1)
    ]
    spans = [
        LockerSpan(bounds[i], bounds[i + 1] - bounds[i])
        for i in range(len(column.lockers))
    ]
    if top_bend_trim:
        spans[0].count -= top_bend_trim
        for span in spans[1:]:
            span.offset_from_top -= top_bend_trim
    for locker, span in zip(column.lockers, spans):
        if span.count <= 0:
            raise LayoutError(
                f"locker {locker} in column {column.number} gets {span.count} segments; "
                "leg too short for this many lockers or trim too large"
            )
    return spans


def assign(layout: Layout) -> Assignment:
    result = Assignment()
    for strip in layout.strips:
        for leg in strip.legs:
            for number in leg.columns:
                column = layout.columns[number]
                for locker, span in zip(
                    column.lockers,
                    split_column(column, leg.length, layout.top_bend_trim),
                ):
                    top_index = leg.index_from_top(span.offset_from_top)
                    bottom_index = leg.index_from_top(
                        span.offset_from_top + span.count - 1
                    )
                    start = min(top_index, bottom_index)
                    result.by_locker.setdefault(locker, []).append(
                        SegmentRange(strip.string, strip.segment, start, span.count)
                    )
    for ranges in result.by_locker.values():
        ranges.sort(key=lambda r: (r.string, r.start))
    return result


def column_of(layout: Layout, locker: int) -> int:
    return next(c.number for c in layout.columns.values() if locker in c.lockers)


def render_table(layout: Layout, assignment: Assignment) -> str:
    lines = [f"{'slot':>4} {'col':>3} {'string':<12} segments"]
    for locker in sorted(assignment.by_locker):
        ranges = assignment.by_locker[locker]
        parts = ", ".join(f"{r.string}[{r.start}..{r.end}]" for r in ranges)
        lines.append(
            f"{locker:>4} {column_of(layout, locker):>3} {ranges[0].string:<12} {parts}"
        )
    lines.append("")
    lines.append(render_unused(layout, assignment))
    return "\n".join(lines)


def render_unused(layout: Layout, assignment: Assignment) -> str:
    lines = []
    for strip in layout.strips:
        for leg in strip.legs:
            for number in leg.columns:
                column = layout.columns[number]
                used = {
                    i
                    for locker in column.lockers
                    for r in assignment.by_locker[locker]
                    if r.string == strip.string and leg.first <= r.start <= leg.last
                    for i in range(r.start, r.end + 1)
                }
                unused = sorted(set(range(leg.first, leg.last + 1)) - used)
                lines.append(
                    f"{strip.string} leg {leg.first}..{leg.last} ({leg.direction}) column {number}: unused {unused}"
                )
    return "\n".join(lines)


def led_fragment(layout: Layout, assignment: Assignment) -> dict[str, Any]:
    return {
        str(locker): {LED_KEY: {CTRL_KEY: [r.to_ctrl(layout.effect) for r in ranges]}}
        for locker, ranges in sorted(assignment.by_locker.items())
    }


def merge_into_config(
    config: dict[str, Any], fragment: dict[str, Any], layout: Layout
) -> dict[str, Any]:
    merged = deepcopy(config)
    slots = merged.setdefault(SLOT_CONFIGURATION_KEY, {})
    missing = [slot for slot in fragment if slot not in slots]
    if missing:
        raise LayoutError(
            f"slots {missing} have LED segments but do not exist in {SLOT_CONFIGURATION_KEY}; "
            "fix the layout columns or add the slots first"
        )
    for slot, entry in fragment.items():
        slots[slot][LED_KEY] = entry[LED_KEY]
    _check_strip_lengths(merged, layout)
    return merged


def _check_strip_lengths(config: dict[str, Any], layout: Layout) -> None:
    device_config = config.get(DEVICE_CONFIGURATION_KEY)
    controllers = (
        device_config.get("led_controllers", [])
        if isinstance(device_config, dict)
        else []
    )
    declared = {
        name: int(string.get("strip_length", 0))
        for controller in controllers
        for name, string in controller.get("strings", {}).items()
    }
    for strip in layout.strips:
        length = declared.get(strip.string)
        if length is None:
            raise LayoutError(
                f"string {strip.string!r} is not declared in led_controllers of the config"
            )
        if length != layout.strip_length:
            raise LayoutError(
                f"string {strip.string!r}: config strip_length {length} != layout strip_length {layout.strip_length}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("layout", type=Path)
    parser.add_argument(
        "--config", type=Path, help="existing vmc.config JSON to enrich with led.ctrl"
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="where to write the result (default: stdout)"
    )
    parser.add_argument(
        "--table",
        action="store_true",
        help="print the locker → segments table and stop",
    )
    parser.add_argument(
        "--fragment", action="store_true", help="print only {slot: {led: ...}} entries"
    )
    args = parser.parse_args(argv)

    try:
        layout = load_layout(args.layout)
        assignment = assign(layout)
        if args.table:
            print(render_table(layout, assignment))
            return 0
        fragment = led_fragment(layout, assignment)
        if args.config:
            result = merge_into_config(
                json.loads(args.config.read_text()), fragment, layout
            )
        elif args.fragment or not args.config:
            result = fragment
        text = json.dumps(result, indent=2)
        if args.output:
            args.output.write_text(text + "\n")
            print(
                f"wrote {args.output} ({len(fragment)} slots with LED segments)",
                file=sys.stderr,
            )
        else:
            print(text)
        return 0
    except (LayoutError, KeyError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
