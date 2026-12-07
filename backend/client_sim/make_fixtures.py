"""把协议演示夹具写成磁盘包目录，供 client_sim CLI / 手工安装使用。

用法：python -m client_sim.make_fixtures [--out client_sim/fixtures]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import region_fixtures as rf  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="生成双格式语言包演示夹具")
    default_out = Path(__file__).resolve().parent / "fixtures"
    ap.add_argument("--out", default=str(default_out))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for scenario in rf.catalog():
        d = out / scenario["name"]
        d.mkdir(parents=True, exist_ok=True)
        for m in scenario["manifests"]:
            (d / f"{m['package_no']}.json").write_text(
                json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        (d / "expected.json").write_text(
            json.dumps({"name": scenario["name"], "title": scenario["title"],
                        "expected_codes": scenario["expected_codes"],
                        "report_ok": scenario["report"]["ok"]},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"fixture {scenario['name']:18s} -> {d}（{len(scenario['manifests'])} 个包）")
    print(f"FIXTURES_READY {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
