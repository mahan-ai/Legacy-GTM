"""WPU13: the isolated LOCAL Convex backend a restore rehearsal restores into
(decisions.md 2026-09-24 17:14: "a local Convex backend is the preferred
isolated target").

**Why this file exists** (the first live rehearsal, 2026-09-24 14:41Z,
stopped at step 0 with `restore:import_failed`). `CONVEX_DEPLOYMENT=
local:<name>` is not a form Convex CLI 1.46 can use on its own: a `local:`
deployment is registered against the linked cloud project, so the CLI
asked the control plane about `<name>` ("You don't have access to the
selected project") and then tried to prompt. `--deployment local` fails the
same way. The CLI's anonymous mode (`CONVEX_AGENT_MODE=anonymous`) avoids
the project but only runs its backend for the life of one command, and
`convex import`/`export`/`data` refuse a backend that is not already
running.

**The form that works, non-interactively, with no cloud project and no
login:** the same `convex-local-backend` binary the CLI itself downloads
and runs for `npx convex dev --local`, started here and kept alive for the
whole rehearsal, addressed as a SELF-HOSTED deployment:

    CONVEX_SELF_HOSTED_URL=http://127.0.0.1:<port>
    CONVEX_SELF_HOSTED_ADMIN_KEY=<admin key minted by the binary's own keygen>

Every CLI command (`env`, `run`, `import`, `export`, `data`, and `dev
--once --env-file` for the code push) accepts that pair. Commands run with
their working directory set to an isolated workspace holding a copy of the
functions, so the repo's `.env.local` and its project link are never read.

**Isolation, belt and braces.** The backend binds to 127.0.0.1 only;
`--disable-beacon` turns off its telemetry; `--convex-http-proxy` points
every `fetch` an action makes at a local port nothing listens on, so no
code on the target can reach Unipile, Slack or Attio even if a placeholder
were ever replaced by a real value; `--local-log-sink` records every
function execution, which is how the rehearsal proves nothing ran before
the target was paused. The database, file storage, workspace and log all
live inside the rehearsal's own workdir (outside git, mode 700) and are
deleted with it.

No secret is ever printed: the admin key and instance secret are written
only to a 0600 env file inside the workdir.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

BINARY_ENV = "CONVEX_LOCAL_BACKEND_BINARY"
BINARY_CACHE_GLOB = os.path.join(os.path.expanduser("~"), ".cache", "convex", "binaries",
                                 "*", "convex-local-backend")
# The discard port. Nothing listens on it, so every action `fetch` routed
# through this "proxy" fails on the machine itself (connection refused).
DEAD_PROXY = "http://127.0.0.1:9"

# Never inherited by a call against a local target: any of these in the
# ambient shell would select a different deployment than the one intended.
SCRUBBED_ENV = (
    "CONVEX_DEPLOYMENT", "CONVEX_DEPLOY_KEY", "CONVEX_URL", "CONVEX_SITE_URL",
    "CONVEX_SELF_HOSTED_URL", "CONVEX_SELF_HOSTED_ADMIN_KEY", "CONVEX_AGENT_MODE",
)


class LocalTargetError(Exception):
    """The local backend could not be started or reached."""


def find_backend_binary(env: dict | None = None) -> str:
    """`$CONVEX_LOCAL_BACKEND_BINARY` when set, else the newest binary the
    Convex CLI has already cached (`~/.cache/convex/binaries/<release>/`;
    release names sort by date). None cached: run `npx convex dev --local
    --once` anywhere once, or point the variable at a binary."""
    env = os.environ if env is None else env
    explicit = env.get(BINARY_ENV)
    if explicit:
        if not os.access(explicit, os.X_OK):
            raise LocalTargetError(f"{BINARY_ENV} is not an executable file")
        return explicit
    found = sorted(p for p in glob.glob(BINARY_CACHE_GLOB) if os.access(p, os.X_OK))
    if not found:
        raise LocalTargetError("no cached convex-local-backend binary found")
    return found[-1]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def write_env_file(path: str, url: str, admin_key: str) -> None:
    with open(path, "w") as f:
        f.write(f"CONVEX_SELF_HOSTED_URL={url}\nCONVEX_SELF_HOSTED_ADMIN_KEY={admin_key}\n")
    os.chmod(path, 0o600)


def scrubbed_env(base: dict, extra: dict) -> dict:
    env = {k: v for k, v in base.items() if k not in SCRUBBED_ENV}
    env.update(extra)
    return env


def build_workspace(workspace: str, functions_src: str, repo_root: str) -> None:
    """An isolated Convex project: `convex.json` pointing at `convex/`, a
    copy of the engine's functions (never a symlink, so nothing the
    rehearsal does can write into the repo), `package.json`, and a
    `node_modules` symlink so the CLI and the bundler resolve the repo's
    own pinned `convex` package."""
    os.makedirs(workspace, mode=0o700, exist_ok=False)
    shutil.copytree(functions_src, os.path.join(workspace, "convex"),
                    ignore=shutil.ignore_patterns("node_modules"))
    with open(os.path.join(workspace, "convex.json"), "w") as f:
        f.write('{\n  "functions": "convex/"\n}\n')
    shutil.copyfile(os.path.join(repo_root, "package.json"), os.path.join(workspace, "package.json"))
    os.symlink(os.path.join(repo_root, "node_modules"), os.path.join(workspace, "node_modules"))


@dataclass
class LocalBackend:
    name: str
    root: str
    workspace: str
    url: str
    admin_key: str
    env_file: str
    log_sink: str
    process: subprocess.Popen | None

    @classmethod
    def start(cls, root: str, name: str, *, functions_src: str, repo_root: str,
              env_file: str | None = None, binary: str | None = None,
              timeout_s: float = 30.0) -> "LocalBackend":
        binary = binary or find_backend_binary()
        os.makedirs(root, mode=0o700, exist_ok=False)
        workspace = os.path.join(root, "workspace")
        build_workspace(workspace, functions_src, repo_root)

        instance_secret = secrets.token_hex(32)
        keygen = subprocess.run(
            [binary, "keygen", "admin-key", "--instance-name", name,
             "--instance-secret", instance_secret],
            capture_output=True, text=True)
        admin_key = keygen.stdout.strip()
        if keygen.returncode != 0 or not admin_key.startswith(f"{name}|"):
            raise LocalTargetError("the backend binary's keygen did not return an admin key")

        port, site_port = free_port(), free_port()
        url = f"http://127.0.0.1:{port}"
        log_sink = os.path.join(root, "functions.log")
        out = open(os.path.join(root, "backend.out"), "w")
        process = subprocess.Popen(
            [binary,
             "--interface", "127.0.0.1",
             "--port", str(port),
             "--site-proxy-port", str(site_port),
             "--instance-name", name,
             "--instance-secret", instance_secret,
             "--local-storage", os.path.join(root, "storage"),
             "--disable-beacon",
             "--convex-http-proxy", DEAD_PROXY,
             "--local-log-sink", log_sink,
             os.path.join(root, "db.sqlite3")],
            stdout=out, stderr=subprocess.STDOUT, cwd=root, start_new_session=True)
        out.close()

        env_file = env_file or os.path.join(root, "target.env")
        write_env_file(env_file, url, admin_key)
        backend = cls(name=name, root=root, workspace=workspace, url=url, admin_key=admin_key,
                      env_file=env_file, log_sink=log_sink, process=process)

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"{url}/instance_name", timeout=2) as resp:
                    if resp.status == 200 and resp.read().decode().strip() == name:
                        return backend
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.25)
        backend.stop()
        raise LocalTargetError("the local backend did not come up")

    def call_env(self, base: dict | None = None) -> dict:
        return scrubbed_env(os.environ if base is None else base, {
            "CONVEX_SELF_HOSTED_URL": self.url,
            "CONVEX_SELF_HOSTED_ADMIN_KEY": self.admin_key,
        })

    def is_running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def settle_log(self, quiet_s: float = 3.0, timeout_s: float = 20.0) -> None:
        """Wait until the function log stops growing. The backend writes its
        log sink a couple of seconds behind the calls (measured: ~2.5 s), so
        stopping it straight after the last call loses the tail."""
        deadline = time.monotonic() + timeout_s
        last_size, quiet_since = -1, time.monotonic()
        while time.monotonic() < deadline:
            try:
                size = os.path.getsize(self.log_sink)
            except OSError:
                size = 0
            if size != last_size:
                last_size, quiet_since = size, time.monotonic()
            elif time.monotonic() - quiet_since >= quiet_s:
                return
            time.sleep(0.25)

    def stop(self) -> None:
        if self.process is None:
            return
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)
        self.process = None

    def function_executions(self) -> list[dict]:
        """`[{"at": epoch ms, "path": "module:fn", "type": ..., "status": ...}]`
        from the backend's own log sink, oldest first."""
        return read_function_executions(self.log_sink)


def functions_digest(functions_dir: str) -> str:
    """sha256 over every file of the pushed functions copy (relative path
    and bytes), so the report names exactly which code the rehearsal ran."""
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(functions_dir):
        dirnames[:] = sorted(d for d in dirnames if d != "node_modules")
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            h.update(os.path.relpath(path, functions_dir).encode() + b"\0")
            with open(path, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def read_function_executions(log_sink: str) -> list[dict]:
    out: list[dict] = []
    try:
        f = open(log_sink)
    except OSError:
        return out
    with f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("topic") != "function_execution":
                continue
            fn = entry.get("function") or {}
            out.append({"at": entry.get("timestamp"), "path": fn.get("path"),
                        "type": fn.get("type"), "status": entry.get("status")})
    out.sort(key=lambda e: e["at"] or 0)
    return out
