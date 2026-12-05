"""列出一个类型需要哪些字段，帮你准备参考条目。只读。

用法：
  python scripts/describe.py --kinds                          列出所有部件种类和可用的部件
  python scripts/describe.py <类型> [--<部件字段> 名字 ...]    列出该类型的参考条目要填哪些字段
字段表由类型文件的片段自动算出，不会和实际渲染脱节。部件字段（--style、--palette……）来自 kinds.yml。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def describe(pack: dict, type_name: str, chosen: dict, library: Path) -> list[str]:
    """chosen：{种类: 部件名}，这些部件提供默认值，参考条目里不必再写。"""
    type_ = kitlib.resolve(pack, kitlib.recipe_kind(pack), type_name, library)
    provided: set = set(type_.get("slot_defaults") or {})
    for kind, name in chosen.items():
        provided |= set(kitlib.resolve(pack, kind, name, library))
    flat: dict[str, list[str]] = {}
    roles: dict[str, set] = {}
    switches = {f["when"] for f in type_["fragments"] if f.get("when")}
    for f in type_["fragments"]:
        for n in kitlib.SLOT.findall(f["text"]):
            if n.startswith("region."):
                continue
            if "." in n:
                role, field = n.split(".", 1)
                roles.setdefault(role, set()).add(field)
            else:
                flat.setdefault(n, []).append(f["id"])
    lines = [f"类型 {type_name}：{type_.get('description', '')}"]
    required = {k: v for k, v in flat.items() if k not in provided}
    lines.append("\n必填字段（参考条目里要写）：")
    lines += [f"  - {k}（用于片段 {', '.join(v)}）" for k, v in sorted(required.items())]
    overridable = sorted(set(flat) & provided)
    if overridable:
        lines.append("\n所选部件已提供默认值，参考条目里写了同名字段就会覆盖：")
        lines += [f"  - {k}" for k in overridable]
    pure = sorted(switches - set(flat))
    if pure:
        lines.append("\n开关（true 或 false，不写等于关闭）：" + "、".join(pure))
    lines.append("\n可选：avoid_extra（追加到防线末尾）")
    if roles:
        lines.append("\n部件必须提供的角色（每个角色含这些字段）：")
        lines += [f"  - {r}（{', '.join(sorted(fs))}）" for r, fs in sorted(roles.items())]
    if type_.get("ratios"):
        lines.append(f"\n支持的比例：{', '.join(type_['ratios'])}（参考条目的 ratio 必须相差 10% 以内）")
    if type_.get("regions"):
        lines.append("\n版式区域（0–1000 网格，[y_min, x_min, y_max, x_max]）。参考条目可用 regions 只覆盖 bbox：")
        lines += [f"  - {rid}（{r['role']}）{r['bbox']}" for rid, r in type_["regions"].items()]
    keys = ", ".join(kitlib.ref_keys(pack))
    lines.append(f"\n固定字段：{keys}；image、status、source 可选。比例、百分比、尺寸这类值必须写成字符串。")
    return lines


def main(argv=None) -> int:
    try:
        pack = kitlib.load_pack()
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        return 1
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("type", nargs="?")
    ap.add_argument("--kinds", action="store_true")
    ap.add_argument("--library", type=Path)
    for spec in pack["kinds"].values():
        if spec["role"] == "values":
            ap.add_argument(f"--{spec['ref_key']}", help=f"按这个{spec['label']}提供的默认值计算")
    a = ap.parse_args(argv)
    lib = a.library or kitlib.library_root()
    try:
        if a.kinds:
            for kind, spec in pack["kinds"].items():
                names = set(pack["parts"].get(kind, {}))
                if (lib / kind).is_dir():
                    names |= {p.stem for p in (lib / kind).glob("*.json") if not p.name.startswith(".")}
                print(f"{spec['label']}（{kind}，参考里用 {spec['ref_key']} 指定）：{', '.join(sorted(names))}")
        elif a.type:
            chosen = {kind: getattr(a, spec["ref_key"]) for kind, spec in pack["kinds"].items()
                      if spec["role"] == "values" and getattr(a, spec["ref_key"])}
            print("\n".join(describe(pack, a.type, chosen, lib)))
        else:
            ap.error("需要类型名或 --kinds")
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
