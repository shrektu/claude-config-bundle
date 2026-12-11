# Machine stack for QA: vmc-service + fake peers

Verified 2026-10-06 on SW-1301. The real vmc-service from a QA worktree in mock mode; one fake-peers
process replaces fm-service, ThingsBoard and the cloud. Side ports only: Sebastian's 4222/6379/6008/5000
stay untouched. Kiosk UI: `clk02-kiosk.md`.

| Part | Start | Port |
|---|---|---|
| Redis | `docker run -d --name clk02-qa-redis -p 127.0.0.1:16379:6379 redis:8.8.0-alpine` | 16379 |
| NATS | `docker run -d --name clk02-qa-nats -p 127.0.0.1:14222:4222 nats:2.14.2` | 14222 |
| fake fm-service + cloud | `~/.cache/claude-qa/clk02/peers_ctl.sh restart <QA venv python>` (`fake_peers.py`) | 15000 / 18090 |
| vmc-service | `~/.cache/claude-qa/clk02/vmc_ctl.sh start <QA worktree> <params dir> <log>` | 16008 |

- `fake_peers.py` serves `GET /v1/configuration/config` (`ui.server_url` → the fake cloud) and
  `/v1/configuration/serial-number`; as the cloud `GET device/storage`, `GET reservations/get_list`,
  `PUT device/storage/restock` (idempotent by `session_id`; RESTOCKED/EMPTY/SKIPPED as in SW-1302),
  `POST device/events`. It records writes, events and NATS traffic (`vmc-service.>`, `fm.>`).
- Control: `POST /qa/reset`, `/qa/storage`, `/qa/reservations`, `/qa/config`, `/qa/mode`
  (`restock`/`storage`/`reservations`: `ok`, `status:<code>`, `hang:<s>`, `apply-then-500`,
  `apply-hang:<s>`), `/qa/doors`; read `GET /qa/state?since=<epoch>`.
- `harness/sitecustomize.py` (on `PYTHONPATH` via `run_vmc.sh`) wraps only `VirtualMuxService`: door
  readings per input from `doors.json` (`"<address>:<input>": 0` = open), each `sequence`/`set_output`
  logged to `hw_writes.jsonl`. The code under test stays untouched.

## Steps

1. QA worktree (SKILL §2); dependencies unchanged: `ln -s ~/projects/clk02/vmc-service/.venv <worktree>/.venv`
   (`worktree remove --force` drops only the link).
2. Settings: copy `av01-motion.yml` (2-module) and `av01-params.yml` from `runs/SW-1301/settings/` to
   `runs/<ID>/settings/` (`VMC_SETTINGS_DIR`); copy the motion file into `<worktree>/settings/`.
3. Redis + NATS, `peers_ctl.sh restart <worktree>/.venv/bin/python`,
   `vmc_ctl.sh start <worktree> runs/<ID>/settings <log>`.
4. Specs: Playwright `request` on `http://127.0.0.1:16008` and `http://127.0.0.1:18090`, helpers from
   `runs/SW-1301/support.ts` (`prepare`, `startAccepted`, `waitForSession`, `holdOpen`, `pulsedSlots`,
   `outputLevels`, `restartVmc`, `killVmcHard`). Rerun at a new SHA: copy the run's `*_<sha>` files and
   point their SHA, `QA_WORKTREE` and log path at yours.
5. Cleanup: `vmc_ctl.sh stop`, `peers_ctl.sh stop`, `docker rm -f clk02-qa-redis clk02-qa-nats`.

## Pitfalls

- AV01 reads `settings/av01-motion.yml` relative to the cwd (`src/av01/utils/settings.py`); only
  `<type>-params.yml` (`mux:`) comes from `VMC_SETTINGS_DIR`. Missing: `MUX communication is disabled:
  mux-service.yml is missing`. In docker the cwd is `/vmc-service` and compose mounts `machines/<type>/`
  on `/vmc-service/settings/`, so the `clk02-machine-docker` file wins.
- The mock releases slot locks with a `sequence` pulse `VirtualMuxService` does not remember: doors read
  closed ~1 s after start and `no_confirmation` does not apply. Hold them open via `/qa/doors`; slot `n` of
  module 1 = input `0:<n+1>`.
- An AV01 sale releases and closes the module door lock (MUX 1 channel 24).
- vmc deduplicates dispenses by `transaction_id`: a unique one per run.
- A CONFIRMING session with an unresolved write cannot be cancelled: `settleMachine` retries the confirm
  with the cloud in `ok` mode.
- The vmc log's `Traceback` count includes exception chains (1 entry = 2) and threads outside the test:
  count the logger's entries (`split` on `[data`).
- `pkill -f <pattern>` also kills the tool's own shell; `vmc_ctl.sh` keeps the PID in a file.
- vmc starts in ~2 s; `vmc_ctl.sh restart` + `QA_MACHINE_TYPE=tcn01` switches the machine type.
