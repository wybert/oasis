"""Zero-dependency HTTP server for the OASIS Web UI."""

from __future__ import annotations

import argparse
import json
import mimetypes
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
if str(WEB_UI_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_UI_DIR))

from server import db as dbmod  # noqa: E402
from server import crisis_api  # noqa: E402
from server.runner import RunManager  # noqa: E402

STATIC_DIR = (WEB_UI_DIR / "static").resolve()

MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}


def _first(params: dict, key: str, default=None):
    vals = params.get(key)
    return vals[0] if vals else default


def _opt_int(value, name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"参数 {name} 需要整数")


def _opt_float(value, name: str) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"参数 {name} 需要数字")


def make_handler(db_roots: list[Path], runner: RunManager, quiet: bool = False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "OasisWebUI/1.0"

        def log_message(self, fmt, *args):
            if not quiet:
                sys.stderr.write("[http] " + (fmt % args) + "\n")

        def _send_json(self, data, status: int = 200):
            body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _send_error_json(self, message: str, status: int = 400):
            self._send_json({"error": message}, status=status)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 2 * 1024 * 1024:
                raise ValueError("请求体过大")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise ValueError("请求体不是合法的 JSON")
            if not isinstance(data, dict):
                raise ValueError("JSON 请求体必须是对象")
            return data

        def _get_db_param(self, params: dict) -> str:
            db_path = _first(params, "db")
            if not db_path:
                raise ValueError("缺少数据库参数 db")
            return db_path

        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            params = parse_qs(parsed.query, keep_blank_values=True)

            if not path.startswith("/api/"):
                return self._serve_static(path)

            try:
                if path == "/api/health":
                    return self._send_json({
                        "ok": True,
                        "oasis_root": str(OASIS_ROOT),
                        "default_db_dir": str(OASIS_ROOT / "data"),
                    })

                if path == "/api/databases":
                    items = dbmod.list_databases(
                        db_roots, active_dbs=runner.active_db_paths()
                    )
                    return self._send_json({"items": items})

                if path == "/api/overview":
                    db_path = self._get_db_param(params)
                    if not Path(db_path).expanduser().is_file():
                        return self._send_error_json(f"数据库不存在: {db_path}", 404)
                    return self._send_json(dbmod.overview(db_path))

                if path == "/api/posts":
                    db_path = self._get_db_param(params)
                    data = dbmod.list_posts(
                        db_path,
                        page=_opt_int(_first(params, "page"), "page") or 1,
                        page_size=_opt_int(_first(params, "page_size"), "page_size") or 20,
                        q=_first(params, "q", "") or "",
                        user_id=_opt_int(_first(params, "user_id"), "user_id"),
                        min_t=_opt_float(_first(params, "min_t"), "min_t"),
                        max_t=_opt_float(_first(params, "max_t"), "max_t"),
                        ptype=_first(params, "type", "all") or "all",
                        sort=_first(params, "sort", "latest") or "latest",
                    )
                    return self._send_json(data)

                if path == "/api/post_detail":
                    db_path = self._get_db_param(params)
                    post_id = _opt_int(_first(params, "post_id"), "post_id")
                    if post_id is None:
                        raise ValueError("缺少 post_id")
                    return self._send_json(dbmod.post_detail(db_path, post_id))

                if path == "/api/users":
                    db_path = self._get_db_param(params)
                    data = dbmod.list_users(
                        db_path,
                        q=_first(params, "q", "") or "",
                        sort=_first(params, "sort", "followers") or "followers",
                        limit=_opt_int(_first(params, "limit"), "limit") or 80,
                        offset=_opt_int(_first(params, "offset"), "offset") or 0,
                    )
                    return self._send_json(data)

                if path == "/api/user_detail":
                    db_path = self._get_db_param(params)
                    user_id = _opt_int(_first(params, "user_id"), "user_id")
                    if user_id is None:
                        raise ValueError("缺少 user_id")
                    trace_limit = _opt_int(_first(params, "trace_limit"), "trace_limit") or 150
                    return self._send_json(dbmod.user_detail(db_path, user_id, trace_limit))

                if path == "/api/network":
                    db_path = self._get_db_param(params)
                    ntype = _first(params, "type", "follow") or "follow"
                    max_nodes = _opt_int(_first(params, "max_nodes"), "max_nodes") or 250
                    return self._send_json(dbmod.network(db_path, ntype, max_nodes))

                if path == "/api/propagation":
                    db_path = self._get_db_param(params)
                    post_id = _opt_int(_first(params, "post_id"), "post_id")
                    return self._send_json(dbmod.propagation(db_path, post_id))

                if path == "/api/crisis_overview":
                    db_path = self._get_db_param(params)
                    return self._send_json(crisis_api.crisis_overview(db_path))

                if path == "/api/crisis_groups":
                    return self._send_json({"items": crisis_api.list_experiment_groups()})

                if path == "/api/scripts":
                    return self._send_json({"items": runner.list_scripts()})

                if path == "/api/runs":
                    return self._send_json({"items": runner.list_runs()})

                if path.startswith("/api/runs/"):
                    run_id = path.rsplit("/", 1)[-1]
                    rec = runner.get_run(run_id)
                    if not rec:
                        return self._send_error_json("任务不存在", 404)
                    return self._send_json(rec)

                return self._send_error_json(f"未知接口: {path}", 404)

            except dbmod.DbError as e:
                return self._send_error_json(str(e), 404 if "不存在" in str(e) else 400)
            except ValueError as e:
                return self._send_error_json(str(e), 400)
            except sqlite3.OperationalError as e:
                return self._send_error_json(f"数据库读取繁忙: {e}", 503)
            except Exception as e:  # noqa: BLE001
                return self._send_error_json(f"服务器内部错误: {type(e).__name__}: {e}", 500)

        def do_POST(self):  # noqa: N802
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            try:
                body = self._read_json_body()
                if path == "/api/runs/demo":
                    return self._send_json(runner.start_demo(body), status=201)
                if path == "/api/runs/script":
                    return self._send_json(runner.start_script(body), status=201)
                if path.startswith("/api/runs/") and path.endswith("/stop"):
                    run_id = path[len("/api/runs/"):-len("/stop")]
                    rec = runner.stop_run(run_id)
                    return self._send_json(rec)
                return self._send_error_json(f"未知接口: {path}", 404)
            except ValueError as e:
                return self._send_error_json(str(e), 400)
            except Exception as e:  # noqa: BLE001
                return self._send_error_json(f"启动/操作失败: {type(e).__name__}: {e}", 500)

        def _serve_static(self, path: str):
            rel = path.lstrip("/") or "index.html"
            candidate = (STATIC_DIR / rel).resolve()
            if not candidate.is_relative_to(STATIC_DIR):
                return self._send_error_json("Forbidden", 403)
            if not candidate.is_file():
                # SPA fallback for clean routes
                if "." not in Path(rel).name:
                    candidate = STATIC_DIR / "index.html"
                else:
                    return self._send_error_json("Not found", 404)
            ext = candidate.suffix.lower()
            ctype = MIME_OVERRIDES.get(ext) or mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
            data = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    db_roots: list[Path] | None = None,
    runs_dir: Path | None = None,
    python_exe: str | None = None,
    quiet: bool = False,
):
    roots = db_roots or [OASIS_ROOT / "data", (runs_dir or (WEB_UI_DIR / "runs")).resolve()]
    runner = RunManager(runs_dir=runs_dir, python_exe=python_exe)
    handler_cls = make_handler(roots, runner, quiet=quiet)
    httpd = ThreadingHTTPServer((host, port), handler_cls)
    httpd.daemon_threads = True
    httpd.runner = runner  # type: ignore[attr-defined]
    return httpd


def main(argv=None):
    parser = argparse.ArgumentParser(description="OASIS Web 可视化与模拟控制台")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--quiet", action="store_true", help="不打印 HTTP 访问日志")
    args = parser.parse_args(argv)

    httpd = create_server(host=args.host, port=args.port, quiet=args.quiet)
    host_shown = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print(f"OASIS Web UI 已启动: http://{host_shown}:{httpd.server_address[1]}", flush=True)
    print("按 Ctrl+C 停止服务。", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服务并清理运行中的模拟子进程...", flush=True)
    finally:
        httpd.runner.shutdown()  # type: ignore[attr-defined]
        httpd.server_close()


if __name__ == "__main__":
    main()
