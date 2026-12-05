"""looks-bakery 核心：加载内容包、检查、渲染。运行时只用 Python 标准库。"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    raise SystemExit("需要 Python 3.10 或更高版本（macOS/Linux 用 python3，Windows 用 py -3）")

SKILL_ROOT = Path(__file__).resolve().parent.parent
PACK_SRC = SKILL_ROOT / "assets" / "pack" / "src"
PACK_DIST = SKILL_ROOT / "assets" / "pack" / "dist" / "pack.json"
GOLDEN_SHIPPED = SKILL_ROOT / "evals" / "golden"
SPEC_VERSION = 1

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLOT = re.compile(r"\{\{([\w.]+)\}\}")
ID = re.compile(r"^[A-Za-z0-9][\w.-]*$")
RESERVED = {"type", "style", "palette", "image", "status", "source", "id"}
OPTIONAL_EXTRA = {"avoid_extra"}
KIND_LABEL = {"types": "类型", "styles": "风格", "palettes": "配色"}


class KitError(Exception):
    """内容或调用不合规。消息面向使用者，说明哪里错了。"""


def library_root() -> Path:
    env = os.environ.get("LOOKS_BAKERY_LIBRARY")
    return Path(env).expanduser() if env else Path.home() / "looks-bakery-library"


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise KitError(f"{path} 不是合法 JSON：{e}") from e


def load_pack() -> dict:
    if not PACK_DIST.exists():
        raise KitError(f"找不到 {PACK_DIST}，先运行 scripts/build.py")
    pack = read_json(PACK_DIST)
    if pack.get("spec_version") != SPEC_VERSION:
        raise KitError(f"内容包的 spec_version 是 {pack.get('spec_version')!r}，引擎需要 {SPEC_VERSION}")
    return pack


def _check_id(name, what: str) -> str:
    if not isinstance(name, str) or not ID.match(name):
        raise KitError(f"{what}的名字不合法：{name!r}（只能用字母、数字、点、下划线、连字符）")
    return name


def resolve(pack: dict, kind: str, name, library: Path, overlay: dict | None = None) -> dict:
    """overlay（计划模拟）优先，其次是个人库里的同名文件，最后是内容包。
    overlay 形如 {"palettes": {"名字": 数据或 None}}，None 表示该项将被删除。"""
    _check_id(name, KIND_LABEL[kind])
    if overlay and name in overlay.get(kind, {}):
        data = overlay[kind][name]
        if data is None:
            raise KitError(f"找不到{KIND_LABEL[kind]} {name!r}（计划会删除它）")
        return data
    p = library / kind / f"{name}.json"
    if p.exists():
        return read_json(p)
    if name in pack[kind]:
        return pack[kind][name]
    raise KitError(f"找不到{KIND_LABEL[kind]} {name!r}")


def find_ref(pack: dict, ref_id: str, library: Path) -> dict:
    _check_id(ref_id, "参考")
    p = library / "refs" / ref_id / "ref.json"
    if p.exists():
        return read_json(p)
    if ref_id in pack["refs"]:
        return pack["refs"][ref_id]
    raise KitError(f"找不到参考 {ref_id!r}")


def list_refs(pack: dict, library: Path) -> list[str]:
    ids = set(pack["refs"])
    refs_dir = library / "refs"
    if refs_dir.is_dir():
        ids |= {d.name for d in refs_dir.iterdir() if not d.name.startswith(".") and (d / "ref.json").exists()}
    return sorted(ids)


# ---------------------------------------------------------------- 检查

def _lookup(ctx: dict, dotted: str):
    cur = ctx
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def check_ref(ref: dict, type_: dict, palette: dict) -> list[str]:
    """参考条目本身的问题：未知字段、值类型、配色色值。"""
    errs: list[str] = []
    when_names = {f["when"] for f in type_["fragments"] if f.get("when")}
    text_names = {n.split(".")[0] for f in type_["fragments"] for n in SLOT.findall(f["text"])}
    used = text_names | when_names
    allowed = RESERVED | used | OPTIONAL_EXTRA
    for k, v in ref.items():
        if k in RESERVED:
            continue
        if k not in allowed:
            errs.append(f"未知字段 {k!r}（可能拼错）")
        elif k in when_names and k not in text_names:
            # 纯开关：必须是布尔值，字符串 "false" 会被当成真
            if not isinstance(v, bool):
                errs.append(f"{k} 必须是 true 或 false，实际是 {v!r}")
        elif not isinstance(v, str):
            errs.append(f"{k} 必须是字符串，实际是 {type(v).__name__} {v!r}（比例、百分比、尺寸要加引号）")
    for role, v in palette.items():
        if isinstance(v, dict):
            if not isinstance(v.get("name"), str):
                errs.append(f"配色 {role}.name 缺失或不是字符串")
            h = v.get("hex")
            if not isinstance(h, str) or not HEX.match(h):
                errs.append(f"配色 {role}.hex 不是 #RRGGBB：{h!r}")
    return errs


def render_ref(ref_id: str, ref: dict, pack: dict, library: Path, palette=None, style=None,
               overlay: dict | None = None) -> str:
    names = {}
    for key, override in (("type", None), ("style", style), ("palette", palette)):
        name = override or ref.get(key)
        if not isinstance(name, str) or not name:
            raise KitError(f"{ref_id}：缺少 {key}")
        names[key] = name
    type_ = resolve(pack, "types", names["type"], library, overlay)
    style_ = resolve(pack, "styles", names["style"], library, overlay)
    pal = resolve(pack, "palettes", names["palette"], library, overlay)

    errs = check_ref(ref, type_, pal)
    ctx = {**style_, **pal, **{k: v for k, v in ref.items() if k not in RESERVED}}
    extra = ctx.get("avoid_extra")
    if extra and isinstance(ctx.get("avoid"), str) and isinstance(extra, str):
        ctx["avoid"] = ctx["avoid"] + "，" + extra

    missing: list[str] = []
    parts: list[str] = []
    for f in type_["fragments"]:
        when = f.get("when")
        if when and not ctx.get(when):
            continue

        def sub(m, fid=f["id"]):
            v = _lookup(ctx, m.group(1))
            if v is None or isinstance(v, (dict, list)):
                missing.append(f"{fid}:{m.group(1)}")
                return ""
            return str(v)

        parts.append(SLOT.sub(sub, f["text"]))
    if missing:
        errs.append("缺少槽位：" + "，".join(missing))
    if errs:
        raise KitError(f"{ref_id}：" + "；".join(errs))
    return "".join(parts)


def render(ref_id: str, palette=None, style=None, library: Path | None = None) -> str:
    lib = library or library_root()
    pack = load_pack()
    return render_ref(ref_id, find_ref(pack, ref_id, lib), pack, lib, palette, style)


# ---------------------------------------------------------------- 内容包校验

def validate_type(name: str, t: dict, blocks: dict) -> list[str]:
    errs: list[str] = []
    frags = t.get("fragments")
    if not isinstance(frags, list) or not frags:
        return [f"类型 {name}：fragments 必须是非空列表"]
    seen: set = set()
    for i, f in enumerate(frags):
        where = f"类型 {name} 第 {i + 1} 个片段"
        if not isinstance(f, dict) or not isinstance(f.get("id"), str):
            errs.append(f"{where}：缺少字符串 id")
            continue
        where = f"类型 {name} 片段 {f['id']}"
        if f["id"] in seen:
            errs.append(f"{where}：id 重复")
        seen.add(f["id"])
        text = f.get("text")
        if not isinstance(text, str) or not text:
            errs.append(f"{where}：缺少 text")
        elif "{{" in SLOT.sub("", text) or "}}" in SLOT.sub("", text):
            errs.append(f"{where}：槽位写法不合法，应为 {{{{名字}}}}")
        covers = f.get("covers")
        if not isinstance(covers, list) or not covers:
            errs.append(f"{where}：covers 必须是非空列表")
        else:
            for c in covers:
                if c not in blocks:
                    errs.append(f"{where}：covers 里的 {c!r} 不在块库中")
        if "when" in f and not isinstance(f["when"], str):
            errs.append(f"{where}：when 必须是槽位名")
    return errs


def validate_style(name: str, s: dict) -> list[str]:
    return [
        f"风格 {name}.{k} 必须是字符串，实际是 {type(v).__name__} {v!r}"
        for k, v in s.items()
        if not isinstance(v, str)
    ]


def validate_palette(name: str, p: dict) -> list[str]:
    errs: list[str] = []
    roles = 0
    for role, v in p.items():
        if isinstance(v, dict):
            roles += 1
            if not isinstance(v.get("name"), str):
                errs.append(f"配色 {name}.{role}.name 缺失或不是字符串")
            h = v.get("hex")
            if not isinstance(h, str) or not HEX.match(h):
                errs.append(f"配色 {name}.{role}.hex 不是 #RRGGBB：{h!r}")
        elif not isinstance(v, str):
            errs.append(f"配色 {name}.{role} 必须是角色对象或字符串，实际是 {v!r}")
    if roles == 0:
        errs.append(f"配色 {name}：没有任何角色")
    return errs


def validate_blocks(b: dict) -> list[str]:
    errs: list[str] = []
    groups = b.get("groups", [])
    for bid, blk in b.get("blocks", {}).items():
        for k in ("name", "group", "question"):
            if not isinstance(blk.get(k), str):
                errs.append(f"块 {bid}.{k} 缺失或不是字符串")
        if blk.get("group") not in groups:
            errs.append(f"块 {bid}：group {blk.get('group')!r} 不在 groups 中")
    return errs


def validate_ref(ref_id: str, ref: dict, pack: dict, library: Path) -> list[str]:
    try:
        render_ref(ref_id, ref, pack, library)
    except KitError as e:
        return [str(e)]
    return []


def validate_pack(pack: dict, library: Path) -> list[str]:
    errs = validate_blocks(pack["blocks"])
    blocks = pack["blocks"].get("blocks", {})
    for n, t in pack["types"].items():
        errs += validate_type(n, t, blocks)
    for n, s in pack["styles"].items():
        errs += validate_style(n, s)
    for n, p in pack["palettes"].items():
        errs += validate_palette(n, p)
    for rid, ref in pack["refs"].items():
        errs += validate_ref(rid, ref, pack, library)
    return errs


def validate_library(pack: dict, library: Path) -> list[str]:
    errs: list[str] = []
    blocks = pack["blocks"].get("blocks", {})
    for kind, fn in (("types", lambda n, d: validate_type(n, d, blocks)),
                     ("styles", validate_style), ("palettes", validate_palette)):
        d = library / kind
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                try:
                    errs += fn(p.stem, read_json(p))
                except KitError as e:
                    errs.append(str(e))
    refs_dir = library / "refs"
    if refs_dir.is_dir():
        for d in sorted(x for x in refs_dir.iterdir() if x.is_dir() and not x.name.startswith(".")):
            rp = d / "ref.json"
            if not rp.exists():
                errs.append(f"{d} 里没有 ref.json")
                continue
            try:
                ref = read_json(rp)
            except KitError as e:
                errs.append(str(e))
                continue
            errs += validate_ref(d.name, ref, pack, library)
            img = ref.get("image")
            if isinstance(img, str) and not (d / img).exists():
                errs.append(f"{d.name}：声明了 image {img!r}，但文件不存在")
    return errs


def golden_targets(pack: dict, library: Path) -> list[tuple[str, Path]]:
    """(参考 id, 标准结果文件)：包里的示例用 evals/golden，个人库的用 <库>/golden。"""
    out = [(rid, GOLDEN_SHIPPED / f"{rid}.txt") for rid in sorted(pack["refs"])]
    refs_dir = library / "refs"
    if refs_dir.is_dir():
        out += [(d.name, library / "golden" / f"{d.name}.txt")
                for d in sorted(refs_dir.iterdir()) if not d.name.startswith(".") and (d / "ref.json").exists()]
    return out
