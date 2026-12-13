"""按作用域读写设置（对齐原版 getActiveAccountScope 的分桶模型）。

原版把设置存成 `settings[scope][key]`，scope ∈ personal / team:<id> / …，
读取时只看 active scope。我们原来是一个平铺 JSON，将来接团队会撞墙。

这里给一层**向后兼容**的读写：
- 写：写进 settings["scopes"][scope][key]，同时保留平铺字段（老代码继续能读）；
- 读：先看 scopes[scope][key]，没有再回落平铺 settings[key]。
"""
from __future__ import annotations

from typing import Any

BUCKET = "scopes"
PERSONAL = "personal"


def scope_key(team_id: str | None) -> str:
    return f"team:{team_id}" if team_id else PERSONAL


def scoped(settings: dict[str, Any] | None, scope: str, key: str, default: Any = None) -> Any:
    settings = settings or {}
    buckets = settings.get(BUCKET) or {}
    bucket = buckets.get(scope) or {}
    if key in bucket:
        return bucket[key]
    return settings.get(key, default)


def with_scoped(settings: dict[str, Any] | None, scope: str, key: str, value: Any,
                write_flat: bool = False) -> dict[str, Any]:
    """返回新的 settings（不改原对象）。

    默认只写桶（真正的隔离）；write_flat=True 时才额外写平铺字段（迁移期兼容用）。
    """
    current = dict(settings or {})
    buckets = dict(current.get(BUCKET) or {})
    bucket = dict(buckets.get(scope) or {})
    bucket[key] = value
    buckets[scope] = bucket
    current[BUCKET] = buckets
    if write_flat:
        current[key] = value  # 兼容层：给还没迁移的老代码
    return current


def migrate_flat(settings: dict[str, Any] | None, scope: str = PERSONAL) -> dict[str, Any]:
    """把顶层平铺键搬进 scopes[scope]，搬完删掉顶层键（一次性迁移）。"""
    current = dict(settings or {})
    buckets = dict(current.get(BUCKET) or {})
    bucket = dict(buckets.get(scope) or {})
    moved = 0
    for key in list(current.keys()):
        if key == BUCKET:
            continue
        if key not in bucket:
            bucket[key] = current.pop(key)
            moved += 1
        else:
            current.pop(key)
    buckets[scope] = bucket
    current[BUCKET] = buckets
    return current
