"""本地客户端模拟器：一个不依赖服务端/数据库的语言包安装客户端。

它与平台共用 ``app.language_packages`` 协议内核（规范的可执行参照），
但拥有自己的文件态安装目录，完整实现：

- 同时读取 flat-v1 平包与 overlay-v1 基础+覆盖组合；
- 安装前校验依赖存在 / 版本精确配对 / 依赖环 / 键身份配对；
- 暂存(staging) -> 原子提交(active 指针 os.replace) 两阶段；
- 模拟传输断开（停在暂存，旧完整组合继续可用）、重试提交、放弃；
- 撤回当前包并回指上一次可用安装；
- ``show`` 输出每个键的最终文本与来源（地区/基础/原文/平包）。
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# 允许从 backend/ 目录直接 `python client_sim/client.py` 运行
if __package__ in (None, ""):
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import language_packages as lp  # noqa: E402


class ClientInstallError(Exception):
    def __init__(self, report: dict[str, Any]):
        self.report = report
        codes = ", ".join(sorted({e["code"] for e in report.get("errors", [])}))
        super().__init__(f"安装被拒绝：{codes}")


@dataclass
class ActiveCombo:
    region: str
    attempt_id: str
    format: str
    package_nos: dict[str, str]
    versions: dict[str, str]
    messages: dict[str, Any]
    released_at: str


class LocalClient:
    def __init__(self, state_dir: str | Path):
        self.root = Path(state_dir)
        (self.root / "staging").mkdir(parents=True, exist_ok=True)
        (self.root / "releases").mkdir(parents=True, exist_ok=True)
        (self.root / "active").mkdir(parents=True, exist_ok=True)
        self.history_path = self.root / "history.jsonl"

    # ---------- 工具 ----------

    @staticmethod
    def load_bundle(source: str | Path | list[dict[str, Any]]) -> list[dict[str, Any]]:
        if isinstance(source, list):
            return [lp.parse_manifest(m) for m in source]
        path = Path(source)
        if path.is_file():
            return [lp.load_manifest_file(str(path))]
        if path.is_dir():
            manifests = []
            for f in sorted(path.glob("*.json")):
                if f.name in ("expected.json", "effective.json", "staging.json", "pointer.json"):
                    continue
                manifests.append(lp.load_manifest_file(str(f)))
            if not manifests:
                raise FileNotFoundError(f"目录 {path} 下没有 *.json 包清单")
            return manifests
        raise FileNotFoundError(f"包来源不存在：{source}")

    def _write_json(self, path: Path, obj: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)

    def _append_history(self, event: dict[str, Any]) -> None:
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _active_path(self, region: str) -> Path:
        return self.root / "active" / f"{region}.json"

    def active(self, region: str) -> ActiveCombo | None:
        p = self._active_path(region)
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return ActiveCombo(
            region=region, attempt_id=data["attempt_id"], format=data.get("format", ""),
            package_nos=data.get("package_nos", {}), versions=data.get("versions", {}),
            messages=data["messages"], released_at=data.get("committed_at", ""),
        )

    def state(self) -> dict[str, Any]:
        active = {}
        for p in (self.root / "active").glob("*.json"):
            data = json.loads(p.read_text(encoding="utf-8"))
            active[p.stem] = {
                "attempt_id": data["attempt_id"], "format": data.get("format"),
                "package_nos": data.get("package_nos"), "committed_at": data.get("committed_at"),
            }
        staging = [str(p.name) for p in (self.root / "staging").iterdir() if p.is_dir()]
        return {"state_dir": str(self.root), "active": active, "staging_attempts": staging}

    # ---------- 安装两阶段 ----------

    def install(
        self,
        source: str | Path | list[dict[str, Any]],
        region: str,
        *,
        fault: str | None = None,
        actor: str = "local-client",
    ) -> dict[str, Any]:
        manifests = self.load_bundle(source)
        report = lp.validate_bundle(manifests)
        if not report["ok"]:
            self._append_history({"event": "install_rejected", "region": region,
                                  "codes": [e["code"] for e in report["errors"]], "actor": actor})
            raise ClientInstallError(report)
        resolved = lp.resolve_bundle(manifests)
        if region not in resolved:
            raise ClientInstallError({"ok": False, "errors": [
                {"code": "REGION_NOT_IN_BUNDLE", "message": f"包中没有地区 {region}"}]})
        combo = resolved[region]
        nos = self._identity(manifests, region)

        attempt = uuid.uuid4().hex[:12]
        stage = self.root / "staging" / attempt
        stage.mkdir(parents=True, exist_ok=True)
        for m in manifests:
            self._write_json(stage / f"{m['package_no']}.json", m)
        self._write_json(stage / "effective.json", combo)
        self._write_json(stage / "staging.json",
                         {"attempt": attempt, "region": region, "fault": fault, "nos": nos})
        self._append_history({"event": "staged", "attempt": attempt, "region": region,
                             "package_nos": nos, "fault": fault, "actor": actor})

        if fault == "disconnect_after_stage":
            # 断开：新组合留在暂存区，active 指针与旧目录原样不动。
            return {"interrupted": True, "attempt_id": attempt, "region": region,
                    "message": "传输中断：新组合在暂存区，旧完整组合继续可用",
                    "active_before": self.active(region).attempt_id if self.active(region) else None}
        return self.commit(attempt, actor=actor)

    def commit(self, attempt_id: str, *, actor: str = "local-client") -> dict[str, Any]:
        stage = self.root / "staging" / attempt_id
        meta_path = stage / "staging.json"
        if not meta_path.exists():
            raise FileNotFoundError(f"暂存尝试不存在：{attempt_id}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        region = meta["region"]
        combo = json.loads((stage / "effective.json").read_text(encoding="utf-8"))

        release_dir = self.root / "releases" / region / attempt_id
        if release_dir.exists():
            shutil.rmtree(release_dir)
        shutil.copytree(stage, release_dir)

        previous = self.active(region)
        pointer = {
            "region": region, "attempt_id": attempt_id, "format": combo["format"],
            "package_nos": meta["nos"], "versions": self._versions_from_combo(combo, meta),
            "messages": combo["messages"],
            "committed_at": _now(),
            "previous_attempt": previous.attempt_id if previous else None,
        }
        # 原子换指针：同目录临时文件 + os.replace，读者永远看到完整的旧/新组合。
        self._write_json(self._active_path(region), pointer)
        # 在该版本 release 目录留存当时指针（含它的上一版），支持连续撤回沿历史回退。
        self._write_json(release_dir / "pointer.json", pointer)
        shutil.rmtree(stage, ignore_errors=True)
        self._append_history({"event": "committed", "attempt": attempt_id, "region": region,
                              "package_nos": meta["nos"], "previous": pointer["previous_attempt"],
                              "actor": actor})
        return {"interrupted": False, "attempt_id": attempt_id, "region": region,
                "package_nos": meta["nos"], "message": "安装成功并原子切换"}

    def abort(self, attempt_id: str) -> dict[str, Any]:
        stage = self.root / "staging" / attempt_id
        if stage.exists():
            shutil.rmtree(stage)
        self._append_history({"event": "aborted", "attempt": attempt_id})
        return {"aborted": attempt_id}

    def withdraw(self, region: str) -> dict[str, Any]:
        """撤回当前包：指针回指 previous_attempt 对应的 release（最后一次可用安装）。"""
        cur = self.active(region)
        if cur is None:
            raise FileNotFoundError(f"地区 {region} 没有已安装组合")
        prev_attempt = self._current_pointer_raw(region).get("previous_attempt")
        if not prev_attempt:
            self._active_path(region).unlink()
            self._append_history({"event": "withdraw", "region": region, "withdrew": cur.attempt_id,
                                   "restored": None})
            return {"withdrew": cur.attempt_id, "restored": None,
                    "message": "已撤回且无更早安装，地区无生效包"}
        prev_dir = self.root / "releases" / region / prev_attempt
        prev_eff = prev_dir / "effective.json"
        prev_meta = prev_dir / "staging.json"
        if not prev_eff.exists():
            raise FileNotFoundError(f"上一次可用安装目录缺失：{prev_dir}")
        combo = json.loads(prev_eff.read_text(encoding="utf-8"))
        meta = json.loads(prev_meta.read_text(encoding="utf-8")) if prev_meta.exists() else {"nos": {}}
        prev_pointer_file = prev_dir / "pointer.json"
        prev_pointer = json.loads(prev_pointer_file.read_text(encoding="utf-8")) if prev_pointer_file.exists() else {}
        pointer = {
            "region": region, "attempt_id": prev_attempt, "format": combo["format"],
            "package_nos": meta.get("nos", cur.package_nos),
            "versions": combo.get("versions", {}),
            "messages": combo["messages"], "committed_at": _now(),
            "previous_attempt": prev_pointer.get("previous_attempt"),
            "restored_from_withdraw": cur.attempt_id,
        }
        self._write_json(self._active_path(region), pointer)
        self._append_history({"event": "withdraw", "region": region, "withdrew": cur.attempt_id,
                              "restored": prev_attempt})
        return {"withdrew": cur.attempt_id, "restored": prev_attempt,
                "package_nos": pointer["package_nos"],
                "message": "已撤回当前包，回退到上一次可用完整组合"}

    def _current_pointer_raw(self, region: str) -> dict[str, Any]:
        p = self._active_path(region)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    @staticmethod
    def _versions_from_combo(combo: dict[str, Any], meta: dict[str, Any]) -> dict[str, str]:
        return combo.get("versions", {})

    @staticmethod
    def _identity(manifests: list[dict[str, Any]], region: str) -> dict[str, str]:
        nos: dict[str, str] = {}
        for m in manifests:
            if m.get("language") == region and m.get("kind") == lp.KIND_OVERLAY:
                nos["region"] = m["package_no"]
                for req in m.get("requires", []):
                    nos["base"] = req["package_no"]
            elif m.get("language") == region and m.get("kind") == lp.KIND_FLAT_REGION:
                nos["flat"] = m["package_no"]
            elif m.get("kind") == lp.KIND_BASE and "base" not in nos:
                nos["base"] = m["package_no"]
        return nos

    def show(self, region: str, keys: list[str] | None = None) -> dict[str, Any]:
        combo = self.active(region)
        if combo is None:
            return {"region": region, "installed": False, "messages": {}}
        messages = combo.messages
        if keys:
            messages = {k: messages[k] for k in keys if k in messages}
        return {
            "region": region, "installed": True, "attempt_id": combo.attempt_id,
            "format": combo.format, "package_nos": combo.package_nos,
            "count": len(combo.messages), "messages": messages,
        }


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
