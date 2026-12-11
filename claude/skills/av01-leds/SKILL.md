---
name: av01-leds
description: AV01 locker LED strips — generate the `led.ctrl` section (`segment_start`/`segment_count`, `led_controllers`, `decorative0/1`) of a ThingsBoard `vmc.config` with the bundled script and merge it without touching the locks. ALWAYS load for locker LEDs, lighting a locker on open/dispense, strip segments, or a fix to such a config, even when Sebastian does not say "skill".
---

`scripts/av01_led_layout.py` (stdlib) turns a JSON layout into `slot_configuration.<id>.led.ctrl` entries
and merges them into a `vmc.config`. Never compute ranges by hand.

## Collect (ask only what the user has not said)

Typical machine: 6 columns, one USB led-controller with two 108-LED strings, each a U-shaped strip whose
two legs serve three columns.

1. **Columns**: locker ids per column, top to bottom (`[first, last]` inclusive, or an explicit list for
   non-contiguous ids); every locker in exactly one column. Bottom-to-top numbering → reverse it or list
   explicitly.
2. **Strips and legs**: per string (`decorative0`, `decorative1`, …) its legs: a contiguous segment
   range, its `direction` and the columns it lights.
   - `up` = index grows towards the top (bottom locker at the first index); `down` = the reverse.
   - A middle column lit from both sides is listed in both legs and gets one ctrl entry per leg.
3. **Strip length**: `led_controllers[].strings.<name>.strip_length`. Indices are `0..strip_length-1`:
   "segments 55..108" on a 108-LED strip means `54..107`.
4. **Top bend trim** (`top_bend_trim`): segments the topmost locker of every column loses to the bend; the
   rest of the column shifts up by as much and keeps its lengths, leaving the lowest segment(s) of each
   leg unused.
5. **Effect**: `pattern` (`solid`/`blink`/`comet`/`bounce`), `on_color`, `off_color`; default `bounce`
   180/180/180 over 50/50/50.
6. **Uneven lockers**: a taller locker → column `{"lockers": [a, b], "heights": [2, 1, 1, …]}`; the leg
   splits proportionally.

## Layout and commands

Start from `assets/layout-6col-2strips.json` (Sebastian's 6-column, 2-strip AV01) and edit only what
differs. `segment` is the led-controller routing key (default 0; an entry without it falls back to the slot's
`lock.mux`).

Save the user's config (pasted or exported from ThingsBoard) to the scratchpad; never write configs into a
repo. Show the table first — the user checks it against the machine — then merge:

```bash
python3 ~/.claude/skills/av01-leds/scripts/av01_led_layout.py LAYOUT.json --table
python3 ~/.claude/skills/av01-leds/scripts/av01_led_layout.py LAYOUT.json --config <scratchpad>/vmc_config.json -o <scratchpad>/vmc_config_with_leds.json
```

Only each listed slot's `led` key is written; `lock`, `device_configuration` and the rest pass through
untouched (never regenerate them), and a layout locker missing from the config is an error. `--fragment`
prints only `{"<slot>": {"led": …}}` entries for pasting into ThingsBoard by hand.

## Validate when vmc-service is around

Run the real parser on the checked-out branch, name that branch in the report and do not switch it; a
rejection about anything other than `led` is a branch mismatch, not an LED problem.

```bash
cd ~/projects/clk02/vmc-service && MACHINE_TYPE=AV01 .venv/bin/python -c "
import json,sys; sys.path.insert(0,'.')
from src.av01.controller.hw_config import load_hw_config_from_fm_raw
raw=json.load(open(sys.argv[1])); hw=load_hw_config_from_fm_raw({'vmc.config': json.dumps(raw)})
print('OK slots', len(hw.slots), 'segments', sum(len(s.led.ctrl) for s in hw.slots.values() if s.led))
" <scratchpad>/vmc_config_with_leds.json
```

## Report

The merged file (SendUserFile when available, else the path asked for), a per-column table of inclusive
ranges, the unused segments per leg, and the assumptions made (equal heights, index base, which leg is
physically left or right).
