"""Read-only SQLite analytics helpers for OASIS simulation databases."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

HASHTAG_RE = re.compile(r"#([A-Za-z0-9_一-鿿]{1,30})#?")

TIMESERIES_TABLES = {
    "post_original": ("post", "original_post_id IS NULL"),
    "repost": ("post", "original_post_id IS NOT NULL"),
    "comment": ("comment", "1=1"),
    "like": ('"like"', "1=1"),
    "follow": ("follow", "1=1"),
}


class DbError(Exception):
    pass


def _connect(db_path: str) -> sqlite3.Connection:
    p = Path(db_path).expanduser().resolve()
    if not p.is_file():
        raise DbError(f"数据库文件不存在: {p}")
    uri = p.as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    return con


def _table_exists(con: sqlite3.Connection, table: str) -> bool:
    clean = table.strip('"')
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (clean,),
    ).fetchone()
    return row is not None


def _scalar(con: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    try:
        row = con.execute(sql, params).fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except sqlite3.OperationalError:
        return 0


def _sort_time_key(value: Any):
    if isinstance(value, (int, float)):
        return (0, float(value))
    s = str(value)
    try:
        return (0, float(s))
    except ValueError:
        return (1, s)


def _time_label(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _post_row_dict(r: sqlite3.Row) -> dict[str, Any]:
    d = dict(r)
    if d.get("content") is None:
        d["content"] = ""
    return d


def _to_int(v: Any) -> int:
    if isinstance(v, bytes):
        return int.from_bytes(v, "little", signed=False)
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _clip(text: Any, n: int) -> str:
    s = str(text or "")
    return s if len(s) <= n else s[:n] + "…"


USER_COLS_CLEAN = (
    "u.user_id, u.agent_id, u.user_name, u.name, u.bio, u.created_at, "
    "CASE WHEN typeof(u.num_followers) = 'blob' THEN 0 ELSE u.num_followers END AS num_followers, "
    "CASE WHEN typeof(u.num_followings) = 'blob' THEN 0 ELSE u.num_followings END AS num_followings"
)


def list_databases(roots: list[Path], active_dbs: set[str] | None = None) -> list[dict]:
    active = {str(Path(p).resolve()) for p in (active_dbs or set())}
    seen: dict[str, dict] = {}
    for root in roots:
        root = root.resolve()
        if not root.is_dir():
            continue
        for p in root.rglob("*.db"):
            try:
                rp = p.resolve()
                if not rp.is_file():
                    continue
                st = rp.stat()
                key = str(rp)
                seen[key] = {
                    "path": key,
                    "name": rp.name,
                    "relpath": str(rp.relative_to(root)),
                    "root": str(root),
                    "size": st.st_size,
                    "mtime": st.st_mtime,
                    "active": key in active,
                }
            except OSError:
                continue
    items = sorted(seen.values(), key=lambda x: x["mtime"], reverse=True)
    return items[:500]


def overview(db_path: str) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        kpis = {
            "users": _scalar(con, "SELECT COUNT(*) FROM user"),
            "posts_original": _scalar(
                con, "SELECT COUNT(*) FROM post WHERE original_post_id IS NULL"
            ),
            "reposts": _scalar(
                con,
                "SELECT COUNT(*) FROM post WHERE original_post_id IS NOT NULL",
            ),
            "comments": _scalar(con, "SELECT COUNT(*) FROM comment"),
            "likes": _scalar(con, 'SELECT COUNT(*) FROM "like"'),
            "dislikes": _scalar(con, 'SELECT COUNT(*) FROM dislike'),
            "follows": _scalar(con, "SELECT COUNT(*) FROM follow"),
            "active_users": _scalar(
                con, "SELECT COUNT(DISTINCT user_id) FROM trace"
            ),
            "trace_count": _scalar(con, "SELECT COUNT(*) FROM trace"),
        }

        ts: dict[str, dict[str, Any]] = defaultdict(dict)
        for key, (table, cond) in TIMESERIES_TABLES.items():
            if not _table_exists(con, table):
                continue
            rows = con.execute(
                f"SELECT created_at AS t, COUNT(*) AS c FROM {table} "
                f"WHERE {cond} GROUP BY created_at"
            ).fetchall()
            for r in rows:
                lbl = _time_label(r["t"])
                ts[lbl]["t"] = lbl
                ts[lbl][key] = int(r["c"])
        timeseries = []
        for lbl in sorted(ts.keys(), key=_sort_time_key):
            entry = ts[lbl]
            for k in TIMESERIES_TABLES:
                entry.setdefault(k, 0)
            timeseries.append(entry)
        # Keep chart readable for very long simulations
        if len(timeseries) > 300:
            step = max(1, len(timeseries) // 300)
            timeseries = timeseries[::step]

        actions = [
            {"action": r["action"], "count": int(r["c"])}
            for r in con.execute(
                "SELECT action, COUNT(*) AS c FROM trace "
                "GROUP BY action ORDER BY c DESC LIMIT 20"
            )
        ] if _table_exists(con, "trace") else []

        top_posts = [
            _post_row_dict(r)
            for r in con.execute(
                "SELECT p.*, u.user_name, u.name, "
                "(SELECT COUNT(*) FROM comment c WHERE c.post_id = p.post_id) "
                "AS comment_count "
                "FROM post p LEFT JOIN user u ON p.user_id = u.user_id "
                "ORDER BY (p.num_likes + p.num_shares * 2 + "
                "(SELECT COUNT(*) FROM comment c WHERE c.post_id = p.post_id) * 2) "
                "DESC, p.post_id ASC LIMIT 8"
            )
        ]

        top_users = [
            dict(r)
            for r in con.execute(
                f"SELECT {USER_COLS_CLEAN}, "
                "(SELECT COUNT(*) FROM post p WHERE p.user_id = u.user_id) "
                "AS post_count, "
                "(SELECT COUNT(*) FROM comment c WHERE c.user_id = u.user_id) "
                "AS comment_count "
                "FROM user u ORDER BY (num_followers * 2 + num_followings) DESC, "
                "post_count DESC LIMIT 8"
            )
        ] if _table_exists(con, "user") else []

        numeric_times = []
        for e in timeseries:
            try:
                numeric_times.append(float(e["t"]))
            except (TypeError, ValueError):
                pass

        return {
            "db_path": str(Path(db_path).resolve()),
            "kpis": kpis,
            "timeseries": timeseries,
            "actions": actions,
            "top_posts": top_posts,
            "top_users": top_users,
            "min_time": min(numeric_times) if numeric_times else None,
            "max_time": max(numeric_times) if numeric_times else None,
        }
    finally:
        con.close()


def list_posts(
    db_path: str,
    page: int = 1,
    page_size: int = 20,
    q: str = "",
    user_id: int | None = None,
    min_t: float | None = None,
    max_t: float | None = None,
    ptype: str = "all",
    sort: str = "latest",
) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        page = max(1, int(page))
        page_size = min(100, max(1, int(page_size)))
        where = []
        params: list[Any] = []
        if q:
            where.append("(p.content LIKE ? OR p.quote_content LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])
        if user_id is not None:
            where.append("p.user_id = ?")
            params.append(int(user_id))
        if min_t is not None:
            where.append("CAST(p.created_at AS REAL) >= ?")
            params.append(float(min_t))
        if max_t is not None:
            where.append("CAST(p.created_at AS REAL) <= ?")
            params.append(float(max_t))
        if ptype == "original":
            where.append("p.original_post_id IS NULL")
        elif ptype == "repost":
            where.append("p.original_post_id IS NOT NULL")

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        total = _scalar(
            con, f"SELECT COUNT(*) FROM post p {where_sql}", tuple(params)
        )

        order_sql = {
            "latest": "p.created_at DESC, p.post_id DESC",
            "oldest": "p.created_at ASC, p.post_id ASC",
            "likes": "p.num_likes DESC, p.post_id DESC",
            "shares": "p.num_shares DESC, p.post_id DESC",
            "comments": ("comment_count DESC, p.num_likes DESC, p.post_id DESC"),
        }.get(sort, "p.created_at DESC, p.post_id DESC")

        rows = con.execute(
            "SELECT p.*, u.user_name, u.name, "
            "(SELECT COUNT(*) FROM comment c WHERE c.post_id = p.post_id) "
            "AS comment_count "
            f"FROM post p LEFT JOIN user u ON p.user_id = u.user_id {where_sql} "
            f"ORDER BY {order_sql} LIMIT ? OFFSET ?",
            tuple(params) + (page_size, (page - 1) * page_size),
        ).fetchall()

        items = [_post_row_dict(r) for r in rows]
        root_ids = {
            r["original_post_id"]
            for r in items
            if r.get("original_post_id") is not None
        }
        root_map: dict[int, dict] = {}
        if root_ids:
            marks = ",".join("?" for _ in root_ids)
            for rr in con.execute(
                "SELECT p.post_id, p.content, p.quote_content, p.created_at, "
                "p.num_likes, p.num_shares, u.user_name, u.name, p.user_id "
                f"FROM post p LEFT JOIN user u ON p.user_id=u.user_id "
                f"WHERE p.post_id IN ({marks})",
                tuple(root_ids),
            ):
                root_map[rr["post_id"]] = dict(rr)
        for item in items:
            item["root_post"] = root_map.get(item.get("original_post_id"))

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": items,
        }
    finally:
        con.close()


def post_detail(db_path: str, post_id: int) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        r = con.execute(
            "SELECT p.*, u.user_name, u.name, u.bio FROM post p "
            "LEFT JOIN user u ON p.user_id = u.user_id WHERE p.post_id = ?",
            (int(post_id),),
        ).fetchone()
        if not r:
            raise DbError(f"帖子不存在: {post_id}")
        post = _post_row_dict(r)
        root_post = None
        if post.get("original_post_id") and post["original_post_id"] != post["post_id"]:
            rr = con.execute(
                "SELECT p.*, u.user_name, u.name FROM post p "
                "LEFT JOIN user u ON p.user_id=u.user_id WHERE p.post_id=?",
                (post["original_post_id"],),
            ).fetchone()
            root_post = _post_row_dict(rr) if rr else None

        comments = [
            dict(x)
            for x in con.execute(
                "SELECT c.*, u.user_name, u.name FROM comment c "
                "LEFT JOIN user u ON c.user_id=u.user_id "
                "WHERE c.post_id=? ORDER BY c.created_at ASC, c.comment_id ASC "
                "LIMIT 500",
                (int(post_id),),
            )
        ]
        likers = [
            dict(x)
            for x in con.execute(
                'SELECT l.user_id, l.created_at, u.user_name, u.name '
                'FROM "like" l LEFT JOIN user u ON l.user_id=u.user_id '
                "WHERE l.post_id=? ORDER BY l.created_at ASC LIMIT 300",
                (int(post_id),),
            )
        ]
        reposts = [
            dict(x)
            for x in con.execute(
                "SELECT p.post_id, p.user_id, p.created_at, p.num_likes, "
                "p.quote_content, u.user_name, u.name FROM post p "
                "LEFT JOIN user u ON p.user_id=u.user_id "
                "WHERE p.original_post_id=? AND p.post_id != ? "
                "ORDER BY p.created_at ASC LIMIT 200",
                (int(post_id), int(post_id)),
            )
        ]
        return {
            "post": post,
            "root_post": root_post,
            "comments": comments,
            "likers": likers,
            "reposts": reposts,
        }
    finally:
        con.close()


def list_users(
    db_path: str,
    q: str = "",
    sort: str = "followers",
    limit: int = 80,
    offset: int = 0,
) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        limit = min(300, max(1, int(limit)))
        offset = max(0, int(offset))
        params: list[Any] = []
        where = ""
        if q:
            where = (
                "WHERE u.user_name LIKE ? OR u.name LIKE ? OR u.bio LIKE ? "
                "OR CAST(u.user_id AS TEXT) = ?"
            )
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%", str(q)])
        order_sql = {
            "followers": "num_followers DESC, num_followings DESC",
            "posts": "post_count DESC, num_followers DESC",
            "active": "trace_count DESC, post_count DESC",
            "id": "u.user_id ASC",
        }.get(sort, "num_followers DESC")

        total = _scalar(con, f"SELECT COUNT(*) FROM user u {where}", tuple(params))
        rows = con.execute(
            f"SELECT {USER_COLS_CLEAN}, "
            "(SELECT COUNT(*) FROM post p WHERE p.user_id=u.user_id) AS post_count, "
            "(SELECT COUNT(*) FROM comment c WHERE c.user_id=u.user_id) "
            "AS comment_count, "
            "(SELECT COUNT(*) FROM trace t WHERE t.user_id=u.user_id) "
            "AS trace_count "
            f"FROM user u {where} ORDER BY {order_sql} LIMIT ? OFFSET ?",
            tuple(params) + (limit, offset),
        ).fetchall()
        return {
            "total": total,
            "items": [dict(r) for r in rows],
            "limit": limit,
            "offset": offset,
        }
    finally:
        con.close()


def user_detail(db_path: str, user_id: int, trace_limit: int = 150) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        r = con.execute(
            f"SELECT {USER_COLS_CLEAN} FROM user u WHERE u.user_id=?",
            (int(user_id),),
        ).fetchone()
        if not r:
            raise DbError(f"用户不存在: {user_id}")
        user = dict(r)
        uid = int(user_id)
        stats = {
            "posts": _scalar(con, "SELECT COUNT(*) FROM post WHERE user_id=?", (uid,)),
            "original_posts": _scalar(
                con,
                "SELECT COUNT(*) FROM post WHERE user_id=? AND original_post_id IS NULL",
                (uid,),
            ),
            "reposts": _scalar(
                con,
                "SELECT COUNT(*) FROM post WHERE user_id=? AND original_post_id IS NOT NULL",
                (uid,),
            ),
            "comments": _scalar(
                con, "SELECT COUNT(*) FROM comment WHERE user_id=?", (uid,)
            ),
            "likes_received": _scalar(
                con,
                'SELECT COUNT(*) FROM "like" l JOIN post p ON l.post_id=p.post_id '
                "WHERE p.user_id=?",
                (uid,),
            ),
            "shares_received": _scalar(
                con,
                "SELECT COALESCE(SUM(num_shares),0) FROM post WHERE user_id=?",
                (uid,),
            ),
        }

        posts = [
            _post_row_dict(x)
            for x in con.execute(
                "SELECT * FROM post WHERE user_id=? ORDER BY created_at DESC, post_id DESC LIMIT 60",
                (uid,),
            )
        ]
        comments = [
            dict(x)
            for x in con.execute(
                "SELECT c.*, p.content AS post_content FROM comment c "
                "LEFT JOIN post p ON c.post_id=p.post_id "
                "WHERE c.user_id=? ORDER BY c.created_at DESC LIMIT 60",
                (uid,),
            )
        ]

        trace_rows = con.execute(
            "SELECT created_at, action, info FROM trace WHERE user_id=? "
            "ORDER BY created_at DESC LIMIT ?",
            (uid, min(500, max(10, int(trace_limit)))),
        ).fetchall()

        parsed = []
        post_ids: set[int] = set()
        comment_ids: set[int] = set()
        follow_ids: set[int] = set()
        for tr in trace_rows:
            info = {}
            try:
                info = json.loads(tr["info"] or "{}")
            except (ValueError, TypeError):
                info = {"raw": str(tr["info"])[:200]}
            parsed.append((tr["created_at"], tr["action"], info))
            for key in ("post_id", "new_post_id", "reposted_id", "quoted_id"):
                if isinstance(info.get(key), int):
                    post_ids.add(info[key])
            if isinstance(info.get("comment_id"), int):
                comment_ids.add(info["comment_id"])
            if tr["action"] == "follow" and isinstance(info.get("follow_id"), int):
                follow_ids.add(info["follow_id"])
            if tr["action"] == "refresh" and isinstance(info.get("posts"), list):
                for p in info["posts"][:10]:
                    if isinstance(p, dict) and isinstance(p.get("post_id"), int):
                        post_ids.add(p["post_id"])

        post_map: dict[int, dict] = {}
        if post_ids:
            ids = list(post_ids)[:2000]
            marks = ",".join("?" for _ in ids)
            for pr in con.execute(
                "SELECT p.post_id, p.content, p.user_id, p.quote_content, "
                "u.user_name FROM post p LEFT JOIN user u ON p.user_id=u.user_id "
                f"WHERE p.post_id IN ({marks})",
                tuple(ids),
            ):
                post_map[pr["post_id"]] = {
                    "post_id": pr["post_id"],
                    "user_name": pr["user_name"],
                    "content": _clip(pr["content"], 180)
                    or (f"[引用] {_clip(pr['quote_content'], 175)}" if pr["quote_content"] else ""),
                }

        comment_map: dict[int, dict] = {}
        if comment_ids:
            ids = list(comment_ids)[:2000]
            marks = ",".join("?" for _ in ids)
            for cr in con.execute(
                "SELECT comment_id, post_id, content FROM comment "
                f"WHERE comment_id IN ({marks})",
                tuple(ids),
            ):
                comment_map[cr["comment_id"]] = dict(cr)

        follow_map: dict[int, dict] = {}
        if follow_ids:
            ids = list(follow_ids)[:2000]
            marks = ",".join("?" for _ in ids)
            for fr in con.execute(
                "SELECT f.follow_id, f.followee_id, u.user_name, u.name "
                "FROM follow f LEFT JOIN user u ON f.followee_id=u.user_id "
                f"WHERE f.follow_id IN ({marks})",
                tuple(ids),
            ):
                follow_map[fr["follow_id"]] = dict(fr)

        traces = []
        for t_val, action, info in parsed:
            entry: dict[str, Any] = {
                "created_at": t_val,
                "action": action,
                "info": {},
            }
            if action == "refresh":
                posts_info = info.get("posts") or []
                previews = []
                for p in posts_info[:6]:
                    if isinstance(p, dict):
                        pid = p.get("post_id")
                        previews.append(
                            {
                                "post_id": pid,
                                "content": _clip(p.get("content"), 120),
                            }
                        )
                entry["info"] = {
                    "posts_count": len(posts_info),
                    "previews": previews,
                }
            elif action == "follow":
                fid = info.get("follow_id")
                entry["info"] = info
                if fid in follow_map:
                    entry["follow_target"] = follow_map[fid]
            else:
                clean_info = {}
                for k, v in info.items():
                    clean_info[k] = v[:400] + "…" if isinstance(v, str) and len(v) > 400 else v
                entry["info"] = clean_info

            pid = info.get("post_id") or info.get("new_post_id")
            if isinstance(pid, int) and pid in post_map:
                entry["target_post"] = post_map[pid]
            if info.get("reposted_id") in post_map:
                entry["source_post"] = post_map[info["reposted_id"]]
            cid = info.get("comment_id")
            if isinstance(cid, int) and cid in comment_map:
                entry["target_comment"] = comment_map[cid]
            traces.append(entry)

        return {
            "user": user,
            "stats": stats,
            "posts": posts,
            "comments": comments,
            "traces": traces,
        }
    finally:
        con.close()


def _communities(node_ids: list[int], adj: dict[int, set[int]]) -> dict[int, int]:
    labels = {nid: i for i, nid in enumerate(node_ids)}
    for _ in range(12):
        changed = False
        for nid in sorted(node_ids, key=lambda x: len(adj.get(x, ())), reverse=True):
            neigh = adj.get(nid, set())
            if not neigh:
                continue
            counts = Counter(labels[n] for n in neigh if n in labels)
            if not counts:
                continue
            best = min(
                (lbl for lbl, c in counts.items() if c == max(counts.values())),
                default=labels[nid],
            )
            if best != labels[nid]:
                labels[nid] = best
                changed = True
        if not changed:
            break
    compact: dict[int, int] = {}
    return {nid: compact.setdefault(lbl, len(compact)) for nid, lbl in labels.items()}


def network(
    db_path: str, ntype: str = "follow", max_nodes: int = 250
) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        max_nodes = min(800, max(10, int(max_nodes)))
        weights: dict[tuple[int, int], int] = defaultdict(int)
        if ntype == "interaction":
            rows = con.execute(
                "SELECT p.user_id AS src, op.user_id AS dst "
                "FROM post p JOIN post op ON p.original_post_id = op.post_id "
                "WHERE p.original_post_id IS NOT NULL AND p.user_id != op.user_id "
                "UNION ALL "
                "SELECT c.user_id AS src, p.user_id AS dst FROM comment c "
                "JOIN post p ON c.post_id = p.post_id "
                "WHERE c.user_id != p.user_id"
            ).fetchall()
            for r in rows:
                weights[(r["src"], r["dst"])] += 1
        else:
            rows = con.execute(
                "SELECT follower_id AS src, followee_id AS dst FROM follow "
                "WHERE follower_id != followee_id"
            ).fetchall()
            for r in rows:
                weights[(r["src"], r["dst"])] += 1

        degree: Counter[int] = Counter()
        adj: dict[int, set[int]] = defaultdict(set)
        for (s, d), w in weights.items():
            degree[s] += w
            degree[d] += w
            adj[s].add(d)
            adj[d].add(s)

        selected = set(nid for nid, _ in degree.most_common(max_nodes))
        edges = [
            {"source": s, "target": d, "weight": w}
            for (s, d), w in weights.items()
            if s in selected and d in selected
        ]
        node_info: dict[int, dict] = {}
        if selected:
            ids = list(selected)
            for i in range(0, len(ids), 900):
                chunk = ids[i:i + 900]
                marks = ",".join("?" for _ in chunk)
                for u in con.execute(
                    f"SELECT {USER_COLS_CLEAN}, "
                    "(SELECT COUNT(*) FROM post p WHERE p.user_id=u.user_id) "
                    "AS post_count FROM user u "
                    f"WHERE u.user_id IN ({marks})",
                    tuple(chunk),
                ):
                    node_info[u["user_id"]] = dict(u)

        comm = _communities(sorted(node_info.keys()), adj)
        # If label propagation collapses into a single giant component, color by
        # influence tiers (degree rank) so communities/tiers stay visually clear.
        if len(set(comm.values())) < 3 and node_info:
            by_deg = sorted(node_info.keys(), key=lambda k: -degree[k])
            total_n = len(by_deg)
            for rank, nid in enumerate(by_deg):
                frac = rank / max(1, total_n)
                comm[nid] = 0 if frac < 0.08 else (1 if frac < 0.25 else (2 if frac < 0.6 else 3))
        nodes = []
        for nid in sorted(selected):
            u = node_info.get(nid, {})
            nodes.append({
                "id": nid,
                "name": u.get("name") or u.get("user_name") or f"User {nid}",
                "user_name": u.get("user_name") or str(nid),
                "value": degree[nid],
                "followers": u.get("num_followers", 0),
                "posts": u.get("post_count", 0),
                "community": comm.get(nid, 0),
            })
        return {
            "nodes": nodes,
            "edges": edges,
            "stats": {
                "total_edges": len(weights),
                "shown_nodes": len(nodes),
                "shown_edges": len(edges),
                "type": ntype,
            },
        }
    finally:
        con.close()


def _build_tree(root_post: dict, reposts: list[dict], trace_parent: dict[int, int]) -> dict:
    root_id = root_post["post_id"]
    root_node = {
        "post_id": root_id,
        "user_id": root_post["user_id"],
        "user_name": root_post.get("user_name") or str(root_post["user_id"]),
        "created_at": root_post["created_at"],
        "content": _clip(root_post.get("content"), 140),
        "depth": 0,
        "children": [],
    }
    nodes = {root_id: root_node}
    depth_map = {root_id: 0}
    ordered = sorted(
        reposts,
        key=lambda r: (_sort_time_key(r["created_at"]), r["post_id"]),
    )
    for rp in ordered:
        pid = rp["post_id"]
        parent_pid = trace_parent.get(pid, root_id)
        if parent_pid not in nodes:
            parent_pid = root_id
        node = {
            "post_id": pid,
            "user_id": rp["user_id"],
            "user_name": rp.get("user_name") or str(rp["user_id"]),
            "created_at": rp["created_at"],
            "content": _clip(rp.get("quote_content"), 100),
            "depth": depth_map[parent_pid] + 1,
            "children": [],
        }
        nodes[pid] = node
        depth_map[pid] = node["depth"]
        nodes[parent_pid]["children"].append(node)
    return root_node


def propagation(db_path: str, post_id: int | None = None) -> dict[str, Any]:
    con = _connect(db_path)
    try:
        top_posts = [
            dict(r)
            for r in con.execute(
                "SELECT p.post_id, p.user_id, p.content, p.created_at, "
                "p.num_likes, p.num_shares, u.user_name, u.name, "
                "(SELECT COUNT(*) FROM post c WHERE c.original_post_id=p.post_id "
                "AND c.post_id != p.post_id) AS repost_cnt, "
                "(SELECT COUNT(DISTINCT c.user_id) FROM post c "
                "WHERE c.original_post_id=p.post_id AND c.post_id != p.post_id) "
                "AS repost_users, "
                "(SELECT COUNT(*) FROM comment cm WHERE cm.post_id=p.post_id) "
                "AS comment_cnt "
                "FROM post p LEFT JOIN user u ON p.user_id=u.user_id "
                "WHERE p.original_post_id IS NULL "
                "ORDER BY repost_cnt DESC, p.num_shares DESC, p.num_likes DESC "
                "LIMIT 30"
            )
        ]

        contents = con.execute(
            "SELECT created_at, content FROM post WHERE content IS NOT NULL "
            "ORDER BY post_id DESC LIMIT 20000"
        ).fetchall()
        tag_counts: Counter[str] = Counter()
        tag_ts: dict[str, Counter] = defaultdict(Counter)
        for r in contents:
            tags = set(HASHTAG_RE.findall(r["content"] or ""))
            lbl = _time_label(r["created_at"])
            for tag in tags:
                tag_counts[tag] += 1
                tag_ts[tag][lbl] += 1
        top_tags = [
            {"tag": t, "count": c}
            for t, c in tag_counts.most_common(20)
        ]
        top_tag_series = []
        for t, _ in tag_counts.most_common(5):
            for lbl, c in tag_ts[t].items():
                top_tag_series.append({"t": lbl, "tag": t, "count": c})

        selected = post_id or (top_posts[0]["post_id"] if top_posts else None)
        cascade = None
        if selected is not None:
            root = con.execute(
                "SELECT p.*, u.user_name, u.name FROM post p "
                "LEFT JOIN user u ON p.user_id=u.user_id WHERE p.post_id=?",
                (int(selected),),
            ).fetchone()
            if root is None:
                raise DbError(f"帖子不存在: {selected}")
            root_d = _post_row_dict(root)
            root_id = root_d["post_id"]

            reposts = [
                dict(r)
                for r in con.execute(
                    "SELECT p.post_id, p.user_id, p.original_post_id, p.content, "
                    "p.quote_content, p.created_at, u.user_name FROM post p "
                    "LEFT JOIN user u ON p.user_id=u.user_id "
                    "WHERE p.original_post_id=? AND p.post_id != ?",
                    (root_id, root_id),
                )
            ]
            trace_parent: dict[int, int] = {}
            repost_post_ids = {r["post_id"] for r in reposts}
            if repost_post_ids and _table_exists(con, "trace"):
                for tr in con.execute(
                    "SELECT info FROM trace WHERE action IN ('repost', 'quote_post')"
                ):
                    try:
                        inf = json.loads(tr["info"] or "{}")
                    except (ValueError, TypeError):
                        continue
                    npid = inf.get("new_post_id")
                    src = inf.get("reposted_id") or inf.get("quoted_id")
                    if isinstance(npid, int) and npid in repost_post_ids and isinstance(src, int):
                        trace_parent[npid] = src

            tree = _build_tree(root_d, reposts, trace_parent)

            # Series: reposts per time, comments on root per time, likes on root per time
            s_map: dict[str, dict[str, Any]] = defaultdict(
                lambda: {"repost": 0, "comment": 0, "like": 0}
            )
            for r in reposts:
                lbl = _time_label(r["created_at"])
                s_map[lbl]["t"] = lbl
                s_map[lbl]["repost"] += 1
            for r in con.execute(
                "SELECT created_at AS t, COUNT(*) AS c FROM comment WHERE post_id=? "
                "GROUP BY created_at",
                (root_id,),
            ):
                lbl = _time_label(r["t"])
                s_map[lbl]["t"] = lbl
                s_map[lbl]["comment"] += int(r["c"])
            for r in con.execute(
                'SELECT created_at AS t, COUNT(*) AS c FROM "like" WHERE post_id=? '
                "GROUP BY created_at",
                (root_id,),
            ):
                lbl = _time_label(r["t"])
                s_map[lbl]["t"] = lbl
                s_map[lbl]["like"] += int(r["c"])
            series = []
            for lbl in sorted(s_map.keys(), key=_sort_time_key):
                e = s_map[lbl]
                e.setdefault("repost", 0)
                e.setdefault("comment", 0)
                e.setdefault("like", 0)
                series.append(e)

            users_set = {r["user_id"] for r in reposts}
            # Compute max depth from nested tree iteratively
            max_depth = 0
            stack = [(tree, 0)]
            while stack:
                nd, d = stack.pop()
                max_depth = max(max_depth, d)
                for ch in nd["children"]:
                    stack.append((ch, d + 1))

            cascade = {
                "root": root_d,
                "tree": tree,
                "series": series,
                "stats": {
                    "reposts": len(reposts),
                    "unique_reposters": len(users_set),
                    "max_depth": max_depth,
                    "comments": _scalar(
                        con, "SELECT COUNT(*) FROM comment WHERE post_id=?", (root_id,)
                    ),
                    "likes": _scalar(
                        con, 'SELECT COUNT(*) FROM "like" WHERE post_id=?', (root_id,)
                    ),
                },
            }

        return {
            "top_posts": top_posts,
            "top_tags": top_tags,
            "top_tag_series": top_tag_series,
            "cascade": cascade,
        }
    finally:
        con.close()
