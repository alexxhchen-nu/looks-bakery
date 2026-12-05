"""把 assets/pack/src 里手写的 YAML 编译成 assets/pack/dist/pack.json。

只有构建时需要 PyYAML；引擎运行时只读 JSON，只用标准库。
用法：
  python scripts/build.py          编译，先校验，通过才写入
  python scripts/build.py --check  不写入；dist 过期或不合规时退出码为 1
没有 PyYAML 时：uv run --with pyyaml python scripts/build.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

try:
    import yaml
except ImportError:
    raise SystemExit("构建需要 PyYAML：uv run --with pyyaml python scripts/build.py")


class StrictLoader(yaml.SafeLoader):
    """拒绝重复的键；其余沿用 SafeLoader。类型陷阱交给校验器处理。"""


def _no_duplicate_keys(loader, node, deep=False):
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"重复的键 {key!r}", key_node.start_mark)
        seen.add(key)
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicate_keys)


def load_yaml(path: Path):
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=StrictLoader)
    except yaml.YAMLError as e:
        raise kitlib.KitError(f"{path} 不是合法 YAML：{e}") from e


def collect(src: Path) -> dict:
    pack: dict = {"spec_version": kitlib.SPEC_VERSION}
    blocks = load_yaml(src / "blocks.yml")
    if not isinstance(blocks, dict):
        raise kitlib.KitError(f"{src / 'blocks.yml'} 必须是对象")
    pack["blocks"] = blocks
    for kind in ("types", "styles", "palettes", "examples"):
        out = {}
        for p in sorted((src / kind).glob("*.yml")):
            data = load_yaml(p)
            if not isinstance(data, dict):
                raise kitlib.KitError(f"{p} 必须是对象")
            if kind != "examples" and data.get("name") != p.stem:
                raise kitlib.KitError(f"{p} 的 name 是 {data.get('name')!r}，必须和文件名 {p.stem!r} 一致")
            out[p.stem] = data
        pack["refs" if kind == "examples" else kind] = out
    return pack


def dump(pack: dict) -> str:
    return json.dumps(pack, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build(check: bool = False, src: Path = kitlib.PACK_SRC, dist: Path = kitlib.PACK_DIST,
          library: Path | None = None) -> str:
    pack = collect(src)
    lib = library or kitlib.SKILL_ROOT / ".no-library"  # 构建只校验内容包本身，不受个人库覆盖影响
    errs = kitlib.validate_pack(pack, lib)
    if errs:
        raise kitlib.KitError("内容包不合规：\n- " + "\n- ".join(errs))
    text = dump(pack)
    if check:
        if not dist.exists() or dist.read_text(encoding="utf-8") != text:
            raise kitlib.KitError(f"{dist} 已过期，请运行 scripts/build.py")
        return "dist 与源文件一致"
    dist.parent.mkdir(parents=True, exist_ok=True)
    tmp = dist.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(dist)
    return f"已写入 {dist}"


if __name__ == "__main__":
    try:
        print(build(check="--check" in sys.argv))
    except kitlib.KitError as e:
        print(e, file=sys.stderr)
        raise SystemExit(1)
