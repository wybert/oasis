"""Simulation task lifecycle manager (background subprocesses + log capture)."""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
DEFAULT_RUNS_DIR = WEB_UI_DIR / "runs"


class RunManager:
    def __init__(self, runs_dir: Path | None = None, python_exe: str | None = None):
        self.runs_dir = Path(runs_dir or DEFAULT_RUNS_DIR).resolve()
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.python_exe = python_exe or sys.executable
        self._lock = threading.RLock()
        self._runs: dict[str, dict[str, Any]] = {}

    def _monitor(self, run_id: str, proc: subprocess.Popen, log_fh) -> None:
        rc = proc.wait()
        with self._lock:
            rec = self._runs.get(run_id)
            if rec:
                rec["returncode"] = rc
                rec["ended_at"] = time.time()
                if rec["stop_requested"]:
                    rec["status"] = "stopped"
                else:
                    rec["status"] = "finished" if rc == 0 else "failed"
        try:
            log_fh.close()
        except OSError:
            pass

    def _launch(
        self,
        name: str,
        mode: str,
        cmd: list[str],
        cwd: Path,
        db_path: str | None,
        params: dict,
    ) -> dict:
        run_id = uuid.uuid4().hex[:10]
        log_path = self.runs_dir / f"run_{run_id}.log"
        log_fh = open(log_path, "w", encoding="utf-8")
        log_fh.write(f"$ {' '.join(shlex.quote(c) for c in cmd)}\n")
        log_fh.flush()

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
        except Exception:
            log_fh.close()
            raise

        rec = {
            "id": run_id,
            "name": name,
            "mode": mode,
            "pid": proc.pid,
            "status": "running",
            "started_at": time.time(),
            "ended_at": None,
            "returncode": None,
            "stop_requested": False,
            "db_path": str(Path(db_path).resolve()) if db_path else None,
            "cmd": cmd,
            "log_path": str(log_path),
            "params": params,
        }
        with self._lock:
            self._runs[run_id] = rec
            # Keep at most 60 run records in memory
            if len(self._runs) > 60:
                oldest = sorted(
                    (r for r in self._runs.values() if r["status"] != "running"),
                    key=lambda r: r["started_at"],
                )
                for old in oldest[: len(self._runs) - 60]:
                    self._runs.pop(old["id"], None)

        t = threading.Thread(
            target=self._monitor,
            args=(run_id, proc, log_fh),
            daemon=True,
        )
        t.start()
        return self.get_run(run_id)

    def start_demo(self, params: dict) -> dict:
        def clamp_int(key, default, lo, hi):
            try:
                v = int(params.get(key, default))
            except (TypeError, ValueError):
                raise ValueError(f"参数 {key} 必须是整数")
            return max(lo, min(hi, v))

        def clamp_float(key, default, lo, hi):
            try:
                v = float(params.get(key, default))
            except (TypeError, ValueError):
                raise ValueError(f"参数 {key} 必须是数字")
            return max(lo, min(hi, v))

        num_agents = clamp_int("num_agents", 60, 4, 1000)
        num_timesteps = clamp_int("num_timesteps", 20, 1, 200)
        step_interval = clamp_float("step_interval", 1.0, 0.05, 60.0)
        activate_prob = clamp_float("activate_prob", 0.85, 0.01, 1.0)
        follow_density = clamp_float("follow_density", 0.03, 0.0, 0.5)
        seed = clamp_int("seed", 42, 0, 10**9)

        run_tag = time.strftime("%Y%m%d_%H%M%S")
        db_path = self.runs_dir / f"demo_{run_tag}_{uuid.uuid4().hex[:6]}.db"
        cmd = [
            self.python_exe,
            str(WEB_UI_DIR / "demo_sim.py"),
            "--db-path", str(db_path),
            "--num-agents", str(num_agents),
            "--num-timesteps", str(num_timesteps),
            "--step-interval", str(step_interval),
            "--activate-prob", str(activate_prob),
            "--follow-density", str(follow_density),
            "--seed", str(seed),
        ]
        return self._launch(
            name=f"演示模拟 ({num_agents} Agent × {num_timesteps} 步)",
            mode="demo",
            cmd=cmd,
            cwd=OASIS_ROOT,
            db_path=str(db_path),
            params=params,
        )

    def list_scripts(self) -> list[dict]:
        items = []
        search_dirs = [OASIS_ROOT / "examples", OASIS_ROOT / "crisis"]
        for base_dir in search_dirs:
            if base_dir.is_dir():
                for p in sorted(base_dir.rglob("*.py")):
                    if p.name == "__init__.py":
                        continue
                    rel = p.relative_to(OASIS_ROOT)
                    items.append({
                        "path": str(rel),
                        "name": p.stem,
                        "dir": str(rel.parent),
                    })
        # Put Scenario A crisis runner first for easy discovery
        items.sort(key=lambda x: (0 if x["path"] == "crisis/run_M0_M4.py" else 1, x["path"]))
        return items

    def start_script(self, params: dict) -> dict:
        script = str(params.get("script") or "").strip()
        if not script:
            raise ValueError("请选择要运行的 Python 脚本")
        script_path = Path(script)
        if not script_path.is_absolute():
            script_path = OASIS_ROOT / script_path
        script_path = script_path.resolve()
        allowed_roots = [
            (OASIS_ROOT / "examples").resolve(),
            (OASIS_ROOT / "crisis").resolve(),
            WEB_UI_DIR,
        ]
        if not any(script_path.is_relative_to(r) for r in allowed_roots):
            raise ValueError("出于安全考虑，仅允许运行 examples/、crisis/ 或 web_ui/ 目录内的脚本")
        if not script_path.is_file() or script_path.suffix != ".py":
            raise ValueError(f"脚本不存在或不是 .py 文件: {script_path}")

        raw_args = params.get("args") or ""
        if isinstance(raw_args, list):
            extra_args = [str(a) for a in raw_args]
        else:
            try:
                extra_args = shlex.split(str(raw_args))
            except ValueError as e:
                raise ValueError(f"参数解析失败（请检查引号配对）: {e}")

        db_hint = str(params.get("db_path") or "").strip() or None
        cmd = [self.python_exe, str(script_path)] + extra_args
        return self._launch(
            name=f"脚本: {script_path.relative_to(OASIS_ROOT)}",
            mode="script",
            cmd=cmd,
            cwd=OASIS_ROOT,
            db_path=db_hint,
            params={"script": str(script_path), "args": raw_args},
        )

    def _force_kill(self, run_id: str) -> None:
        with self._lock:
            rec = self._runs.get(run_id)
            if not rec or rec["status"] != "running":
                return
            pid = rec["pid"]
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def stop_run(self, run_id: str) -> dict:
        with self._lock:
            rec = self._runs.get(run_id)
            if not rec:
                raise ValueError(f"任务不存在: {run_id}")
            if rec["status"] != "running":
                return self.get_run(run_id)
            rec["stop_requested"] = True
            pid = rec["pid"]
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except PermissionError:
            pass
        timer = threading.Timer(3.0, self._force_kill, args=(run_id,))
        timer.daemon = True
        timer.start()
        time.sleep(0.05)
        return self.get_run(run_id)

    def active_db_paths(self) -> set[str]:
        with self._lock:
            return {
                r["db_path"]
                for r in self._runs.values()
                if r["status"] == "running" and r["db_path"]
            }

    def _serialize(self, rec: dict, log_lines: int) -> dict:
        d = {k: v for k, v in rec.items() if k != "stop_requested"}
        log_tail = ""
        try:
            p = Path(rec["log_path"])
            if p.is_file():
                with open(p, "rb") as f:
                    f.seek(0, os.SEEK_END)
                    size = f.tell()
                    read_size = min(size, 65536)
                    f.seek(size - read_size)
                    text = f.read().decode("utf-8", errors="replace")
                    lines = text.splitlines()
                    # Drop the echoed command line from tail for readability
                    log_tail = "\n".join(lines[-log_lines:])
        except OSError:
            log_tail = ""
        d["log_tail"] = log_tail
        d["duration"] = (rec["ended_at"] or time.time()) - rec["started_at"]
        return d

    def list_runs(self, log_lines: int = 25) -> list[dict]:
        with self._lock:
            recs = sorted(
                self._runs.values(), key=lambda r: r["started_at"], reverse=True
            )
            return [self._serialize(r, log_lines) for r in recs]

    def get_run(self, run_id: str, log_lines: int = 150) -> dict | None:
        with self._lock:
            rec = self._runs.get(run_id)
            return self._serialize(rec, log_lines) if rec else None

    def shutdown(self) -> None:
        with self._lock:
            running_ids = [rid for rid, r in self._runs.items() if r["status"] == "running"]
        for rid in running_ids:
            try:
                self.stop_run(rid)
            except Exception:
                pass
