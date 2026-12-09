---
name: colab-operator
description: Operates Google Colab CPU, GPU and TPU runtimes headlessly via the google-colab-cli (`colab`) tool - ADC auth setup and verification, compute-unit quota checks, ephemeral one-shot `colab run` jobs, stateful session lifecycle and teardown, parallel worker `--config` isolation, non-interactive safety, log export and failure recovery. Use for ML/ASR experiments, eval runs, or heavy Python compute on Colab.
---

# Operating Google Colab headlessly (`colab`)

Installed by the kit's `orca/install.sh` (source: `orca/bot-skills/colab-operator/` in the kit);
edit it there, not here.

## Installation check

Check `command -v colab && colab version`. If missing, install with `uv tool install google-colab-cli`
(or `pip install google-colab-cli`).

## Headless authentication (`--auth=adc`)

- Pass `--auth=adc` **before** the subcommand (for example `colab --auth=adc sessions`). The default
  auth mode is `oauth2`, which opens an interactive browser consent flow unsuitable for headless runs.
- Verify credentials in one read-only call: `colab --auth=adc whoami` (prints active email, scopes,
  audience, expiry) or `colab --auth=adc sessions` (lists server-side assignments).
- When `whoami` or a command returns 401/403 due to missing credentials or scopes, give the owner
  this command to run interactively (agents do not run interactive OAuth logins):
  ```sh
  gcloud auth application-default login \
    --disable-quota-project \
    --scopes=openid,https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/userinfo.email,https://www.googleapis.com/auth/colaboratory
  ```
  `colaboratory` and `userinfo.email` are required by `colab.research.google.com` (otherwise 401);
  `openid` and `cloud-platform` are required by `gcloud`; `--disable-quota-project` avoids colliding
  with an unrelated default `gcloud` quota project.
- Do not confuse `colab auth` with CLI auth: `colab auth` injects VM-side GCP credentials into a
  running kernel (for in-VM GCS/BigQuery calls) and requires an interactive TTY. Fixing a CLI
  401/403 happens through ADC above, not `colab auth`.
- The default Tunnel API works without enabling `colaboratory.googleapis.com` in GCP. Leave
  `--public-api` and `COLAB_CLI_PUBLIC_API` unset unless explicitly targeting the Public API.

## Quota and cost discipline

- Run `colab --auth=adc usage` before allocating any GPU or TPU runtime.
- Do not start new billable GPU/TPU runs when compute-unit balance is nearly exhausted (for example
  >= 90% used or low remaining balance) without asking the owner first.
- Start with CPU (omit `--gpu` and `--tpu`) or `--gpu T4` unless heavier accelerators (`L4`, `G4`,
  `A100`, `H100`, or `--tpu v5e1` / `--tpu v6e1`) are clearly warranted. `--high-mem` requests a
  high-RAM shape on Pro/Pro+ (ignored for `L4` and TPUs).
- Gotcha: an unrecognized `--gpu` value silently falls back to `A100`, burning extra units or
  failing with HTTP 400. Verify exact accelerator names before launching.

## Zero idle burn

### Prefer ephemeral one-shot jobs (`colab run`)

```sh
colab --auth=adc run [--gpu T4] [--timeout 0] script.py [args...]
```

- Provisions a fresh VM, runs `script.py` with `sys.argv` and `__name__ == "__main__"`, writes
  `[colab] ...` status lines to stderr and script output cleanly to stdout, propagates CPython exit
  codes, and auto-stops the VM even when the script fails (unless `--keep` is passed).
- Pass `--timeout 0` for jobs that can go quiet for more than the default 30 s no-output timeout.
  A missing local script exits non-zero before allocating a VM.

### Stateful sessions (only when needed)

Use a stateful session only when incremental kernel state, cached packages, or multi-step file sync
saves material work. Kernel state persists across `exec` calls; default working directory is
`/content` (prefer absolute `/content/...` paths).

- Create with an explicit name (omitting `-s` generates a random 6-hex name):
  `colab --auth=adc new -s <name> [--gpu T4]`
- Execute a local script or notebook (`.ipynb` writes `<basename>_output.ipynb`; `--output-image
  <path>` saves plots): `colab --auth=adc exec -s <name> -f script.py [--timeout 0] [--env K=V]`
- Install packages (`uv pip install --system`, falling back to `pip`):
  `colab --auth=adc install -s <name> pkg1 pkg2` or `-r requirements.txt`
- Sync files: `colab --auth=adc upload -s <name> <local> /content/<remote>` and
  `colab --auth=adc download -s <name> /content/<remote> <local>`
- One-shot remote shell command in `/content` (propagates exit code; add `</dev/null` and redirect
  output when running under a TTY-allocating wrapper so output stays byte-exact):
  `colab --auth=adc ssh -s <name> -- <cmd>`
- Tear down as soon as the task ends and verify nothing stays allocated:
  `colab --auth=adc stop -s <name> && colab --auth=adc sessions`

## Parallel worker isolation

Local session state defaults to `~/.config/colab-cli/sessions.json`. Whenever multiple bots or
workers may use Colab concurrently, pass the global `--config <scratch-path>` flag **before** the
subcommand so session state files do not overwrite each other:

```sh
colab --auth=adc --config /tmp/colab-<job>.json run --gpu T4 --timeout 0 script.py
```

## Non-interactive safety

- Do not run interactive TTY commands from an agent:
  - `colab repl` without piped stdin (hangs waiting for a TTY; piped stdin exits on EOF);
  - bare `colab ssh` without `-- CMD` (opens an interactive shell and auto-creates a billable VM if
    no session exists);
  - `colab auth` and `colab drivemount` (both require an interactive human at the terminal).
- Handle untrusted arguments safely: pass values via `--env NAME=VALUE` and execute them from Python
  with `subprocess.run(["cmd", "--", os.environ["NAME"]], check=True)`, or pass separate argv items
  after `--` to `colab ssh -s <name> -- cmd -- "$val"`.
- Do not interpolate untrusted text into shell command strings, IPython `!cmd` lines (`!cmd` expands
  `{expr}` as Python even inside quotes, expands `$var` outside single quotes, and does not fail the
  kernel on non-zero shell exit), or `%%bash` cells (also incompatible with `--env`). Pass
  non-interactive flags such as `apt-get -y`.

## Inspection and recovery

- **Status:** `colab --auth=adc status -s <name>` (hardware, `IDLE`/`BUSY`, last execution).
- **Logs and notebook export:** `colab --auth=adc log -s <name> [-n 20] [-t TYPE]`; export session
  history with `colab --auth=adc log -s <name> -o summary.ipynb` (also `.md`, `.txt`, `.jsonl`).
- **Browser attach URL:** `colab --auth=adc url -s <name>` prints a link attaching the Colab web UI
  to the running CLI session (omit `--open` in headless runs).
- **Wedged or timed-out kernel:** `colab --auth=adc restart-kernel -s <name>` resets the kernel
  without releasing the VM; if still stuck, `stop` and `new`.
- **Pruned session (HTTP 404 or 401 on `exec`):** the backend reclaimed the VM and `exec` clears
  stale local state automatically. Confirm with `colab --auth=adc sessions` and re-create with
  `colab --auth=adc new -s <name>`.
- **Unavailable accelerator (HTTP 400 on `new`/`run`):** no quota or tier entitlement for that
  accelerator. Fall back to `--gpu T4` or CPU (omit `--gpu` and `--tpu`).
- **SSH concurrency limit (HTTP 429):** retry with `colab --auth=adc ssh --force -s <name> -- <cmd>`
  to clear a stale SSH slot, or fall back to `exec` with `subprocess.run(..., check=True)`.
