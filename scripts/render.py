"""把一条参考渲染成提示词，输出到标准输出。只读，不写任何文件。

用法：
  python scripts/render.py <参考id> [--palette 名] [--style 名] [--library 目录]
  python scripts/render.py --list
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref_id", nargs="?")
    ap.add_argument("--palette")
    ap.add_argument("--style")
    ap.add_argument("--library", type=Path)
    ap.add_argument("--list", action="store_true", help="列出可用的参考 id")
    a = ap.parse_args(argv)
    lib = a.library or kitlib.library_root()
    try:
        if a.list:
            print("\n".join(kitlib.list_refs(kitlib.load_pack(), lib)))
        elif a.ref_id:
            print(kitlib.render(a.ref_id, a.palette, a.style, lib))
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
