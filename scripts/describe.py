"""列出一个类型需要哪些字段，帮你准备参考条目。只读。

用法：
  python scripts/describe.py --types                      列出所有类型、风格、配色
  python scripts/describe.py <类型> [--style 风格]         列出该类型的参考条目要填哪些字段
字段表由类型文件的片段自动算出，不会和实际渲染脱节。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def describe(type_name: str, style_name: str | None, library: Path) -> list[str]:
    pack = kitlib.load_pack()
    type_ = kitlib.resolve(pack, "types", type_name, library)
    style = kitlib.resolve(pack, "styles", style_name, library) if style_name else {}
    flat: dict[str, list[str]] = {}
    roles: dict[str, set] = {}
    switches = {f["when"] for f in type_["fragments"] if f.get("when")}
    for f in type_["fragments"]:
        for n in kitlib.SLOT.findall(f["text"]):
            if "." in n:
                role, field = n.split(".", 1)
                roles.setdefault(role, set()).add(field)
            else:
                flat.setdefault(n, []).append(f["id"])
    text_names = set(flat)
    lines = [f"类型 {type_name}：{type_.get('description', '')}"]
    required = {k: v for k, v in flat.items() if k not in style}
    lines.append("\n必填字段（参考条目里要写）：")
    lines += [f"  - {k}（用于片段 {', '.join(v)}）" for k, v in sorted(required.items())]
    if style_name:
        lines.append(f"\n风格 {style_name} 已提供默认值，参考条目里写了同名字段就会覆盖：")
        lines += [f"  - {k}" for k in sorted(set(flat) & set(style))]
    pure = sorted(switches - text_names)
    if pure:
        lines.append("\n开关（true 或 false，不写等于关闭）：" + "、".join(pure))
    lines.append("\n可选：avoid_extra（追加到防线末尾）")
    lines.append("\n配色必须提供的角色（每个角色含 name 和 hex）：")
    lines += [f"  - {r}（{', '.join(sorted(fs))}）" for r, fs in sorted(roles.items())]
    lines.append("\n固定字段：type、style、palette；image、status、source 可选。"
                 "比例、百分比、尺寸这类值必须写成字符串。")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("type", nargs="?")
    ap.add_argument("--style")
    ap.add_argument("--types", action="store_true")
    ap.add_argument("--library", type=Path)
    a = ap.parse_args(argv)
    lib = a.library or kitlib.library_root()
    try:
        if a.types:
            pack = kitlib.load_pack()
            for kind in ("types", "styles", "palettes"):
                names = set(pack[kind])
                if (lib / kind).is_dir():
                    names |= {p.stem for p in (lib / kind).glob("*.json")}
                print(f"{kitlib.KIND_LABEL[kind]}：{', '.join(sorted(names))}")
        elif a.type:
            print("\n".join(describe(a.type, a.style, lib)))
        else:
            ap.error("需要类型名或 --types")
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
