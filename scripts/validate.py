"""校验内容包和个人库；可选地对照标准渲染结果（golden）。默认只读。

用法：
  python scripts/validate.py                       校验内容包和个人库
  python scripts/validate.py --golden              另外把每条参考的渲染结果和标准结果逐字比对
  python scripts/validate.py --update-golden 参考id  只为这一条参考生成标准结果；已存在时拒绝覆盖
  python scripts/validate.py --update-golden 参考id --overwrite  确认变化是有意的之后，覆盖旧的标准结果
退出码：0 通过，1 有问题。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", type=Path)
    ap.add_argument("--golden", action="store_true")
    ap.add_argument("--update-golden", metavar="参考id")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    lib = a.library or kitlib.library_root()
    try:
        pack = kitlib.load_pack()
        errs = kitlib.validate_pack(pack, lib) + kitlib.validate_library(pack, lib)
        if a.update_golden and not errs:
            targets = [(r, g) for r, g in kitlib.golden_targets(pack, lib) if r == a.update_golden]
            if not targets:
                errs.append(f"找不到参考 {a.update_golden!r}")
            for rid, gpath in targets:
                if gpath.exists() and not a.overwrite:
                    errs.append(f"{gpath} 已存在，拒绝覆盖；确认渲染结果的变化是有意的之后，再加 --overwrite")
                    continue
                gpath.parent.mkdir(parents=True, exist_ok=True)
                gpath.write_text(kitlib.render(rid, library=lib), encoding="utf-8")
                print(f"已写入 {gpath}")
        elif a.golden and not errs:
            for rid, gpath in kitlib.golden_targets(pack, lib):
                text = kitlib.render(rid, library=lib)
                if not gpath.exists():
                    errs.append(f"{rid}：没有标准结果 {gpath}（用 --update-golden {rid} 生成并人工确认）")
                elif gpath.read_text(encoding="utf-8").rstrip("\n") != text:
                    errs.append(f"{rid}：渲染结果和 {gpath} 不一致")
    except kitlib.KitError as e:
        errs = [str(e)]
    if errs:
        print("\n".join(f"- {e}" for e in errs), file=sys.stderr)
        return 1
    print("通过")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
