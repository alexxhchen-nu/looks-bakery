"""把一条参考渲染成提示词，输出到标准输出。只读，不写任何文件。

用法：
  python scripts/render.py <参考id> [--<部件字段> 名字 ...] [--library 目录]
  python scripts/render.py --list
部件字段由 assets/pack/src/kinds.yml 登记，例如 --style、--palette；新登记一种部件，它的选项会自动出现。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def main(argv=None) -> int:
    try:
        pack = kitlib.load_pack()
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        return 1
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref_id", nargs="?")
    ap.add_argument("--library", type=Path)
    ap.add_argument("--list", action="store_true", help="列出可用的参考 id")
    for kind, spec in pack["kinds"].items():
        if spec["role"] == "values":
            ap.add_argument(f"--{spec['ref_key']}", help=f"临时换成别的{spec['label']}")
    a = ap.parse_args(argv)
    lib = a.library or kitlib.library_root()
    overrides = {spec["ref_key"]: getattr(a, spec["ref_key"]) for spec in pack["kinds"].values()
                 if spec["role"] == "values" and getattr(a, spec["ref_key"])}
    try:
        if a.list:
            print("\n".join(kitlib.list_refs(pack, lib)))
        elif a.ref_id:
            print(kitlib.render_ref(a.ref_id, kitlib.find_ref(pack, a.ref_id, lib), pack, lib, overrides))
        else:
            ap.error("需要参考 id 或 --list")
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
