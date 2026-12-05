"""looks-bakery 核心：加载内容包、检查、渲染。运行时只用 Python 标准库。

引擎不认识任何具体的部件种类（类型、风格、配色……）。种类由 assets/pack/src/kinds.yml 登记，
构建后放在 pack["kinds"]；所有部件在 pack["parts"][种类][名字]。
"""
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
SPEC_VERSION = 2

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLOT = re.compile(r"\{\{([\w.]+)\}\}")
ID = re.compile(r"^[A-Za-z0-9][\w.-]*$")
REF_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
FIXED_REF_KEYS = {"image", "status", "source", "id"}
OPTIONAL_EXTRA = {"avoid_extra"}
RESERVED_DIRS = {"refs", "golden"}


class KitError(Exception):
    """内容或调用不合规。消息面向使用者，说明哪里错了。"""


def home_root() -> Path:
    """用户数据根目录：下面分 library（长期）和 projects（每个任务一个文件夹）。"""
    env = os.environ.get("LOOKS_BAKERY_HOME")
    return Path(env).expanduser() if env else Path.home() / "looks-bakery"


def library_root() -> Path:
    """个人库。LOOKS_BAKERY_LIBRARY 优先，其次 <home>/library。"""
    env = os.environ.get("LOOKS_BAKERY_LIBRARY")
    return Path(env).expanduser() if env else home_root() / "library"


def projects_root() -> Path:
    """工作区。LOOKS_BAKERY_PROJECTS 优先，其次 <home>/projects。"""
    env = os.environ.get("LOOKS_BAKERY_PROJECTS")
    return Path(env).expanduser() if env else home_root() / "projects"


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
        raise KitError(f"内容包的 spec_version 是 {pack.get('spec_version')!r}，引擎需要 {SPEC_VERSION}，请重新运行 scripts/build.py")
    return pack


# ---------------------------------------------------------------- 种类注册表

def recipe_kind(pack: dict) -> str:
    return next(k for k, v in pack["kinds"].items() if v["role"] == "recipe")


def value_kinds(pack: dict) -> list[str]:
    """role 为 values 的种类，按合并顺序（order 从小到大）排列。"""
    return sorted((k for k, v in pack["kinds"].items() if v["role"] == "values"),
                  key=lambda k: pack["kinds"][k]["order"])


def ref_keys(pack: dict) -> list[str]:
    return [v["ref_key"] for v in pack["kinds"].values()]


def reserved_keys(pack: dict) -> set[str]:
    return set(ref_keys(pack)) | FIXED_REF_KEYS


def _check_id(name, what: str) -> str:
    if not isinstance(name, str) or not ID.match(name):
        raise KitError(f"{what}的名字不合法：{name!r}（只能用字母、数字、点、下划线、连字符）")
    return name


def resolve(pack: dict, kind: str, name, library: Path, overlay: dict | None = None) -> dict:
    """overlay（计划模拟）优先，其次是个人库里的同名文件，最后是内容包。
    overlay 形如 {"palettes": {"名字": 数据或 None}}，None 表示该项将被删除。"""
    label = pack["kinds"][kind]["label"]
    _check_id(name, label)
    if overlay and name in overlay.get(kind, {}):
        data = overlay[kind][name]
        if data is None:
            raise KitError(f"找不到{label} {name!r}（计划会删除它）")
        return data
    p = library / kind / f"{name}.json"
    if p.exists():
        return read_json(p)
    if name in pack["parts"].get(kind, {}):
        return pack["parts"][kind][name]
    raise KitError(f"找不到{label} {name!r}")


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


# ---------------------------------------------------------------- 校验器（按名字登记，种类通过名字选用）

def validate_fragments(label: str, name: str, t, blocks: dict) -> list[str]:
    if not isinstance(t, dict):
        return [f"{label} {name}：必须是对象"]
    frags = t.get("fragments")
    if not isinstance(frags, list) or not frags:
        return [f"{label} {name}：fragments 必须是非空列表"]
    errs: list[str] = []
    seen: set = set()
    for i, f in enumerate(frags):
        where = f"{label} {name} 第 {i + 1} 个片段"
        if not isinstance(f, dict) or not isinstance(f.get("id"), str):
            errs.append(f"{where}：缺少字符串 id")
            continue
        where = f"{label} {name} 片段 {f['id']}"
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


def validate_flat_strings(label: str, name: str, s, blocks: dict) -> list[str]:
    if not isinstance(s, dict):
        return [f"{label} {name}：必须是对象"]
    return [f"{label} {name}.{k} 必须是字符串，实际是 {type(v).__name__} {v!r}"
            for k, v in s.items() if not isinstance(v, str)]


def validate_color_roles(label: str, name: str, p, blocks: dict) -> list[str]:
    if not isinstance(p, dict):
        return [f"{label} {name}：必须是对象"]
    errs: list[str] = []
    roles = 0
    for role, v in p.items():
        if isinstance(v, dict):
            roles += 1
            if not isinstance(v.get("name"), str):
                errs.append(f"{label} {name}.{role}.name 缺失或不是字符串")
            h = v.get("hex")
            if not isinstance(h, str) or not HEX.match(h):
                errs.append(f"{label} {name}.{role}.hex 不是 #RRGGBB：{h!r}")
        elif not isinstance(v, str):
            errs.append(f"{label} {name}.{role} 必须是角色对象或字符串，实际是 {v!r}")
    if roles == 0:
        errs.append(f"{label} {name}：没有任何角色")
    return errs


def validate_named_items(label: str, name: str, d, blocks: dict) -> list[str]:
    if not isinstance(d, dict):
        return [f"{label} {name}：必须是对象"]
    errs: list[str] = []
    items = 0
    for k, v in d.items():
        if isinstance(v, dict):
            items += 1
            if not isinstance(v.get("name"), str):
                errs.append(f"{label} {name}.{k}.name 缺失或不是字符串")
            errs += [f"{label} {name}.{k}.{f} 必须是字符串，实际是 {type(x).__name__} {x!r}"
                     for f, x in v.items() if not isinstance(x, str)]
        elif not isinstance(v, str):
            errs.append(f"{label} {name}.{k} 必须是字符串或带 name 的对象，实际是 {v!r}")
    if items == 0:
        errs.append(f"{label} {name}：没有任何条目")
    return errs


VALIDATORS = {
    "fragments": validate_fragments,
    "flat_strings": validate_flat_strings,
    "color_roles": validate_color_roles,
    "named_items": validate_named_items,
}


def run_validator(pack: dict, kind: str, name: str, data) -> list[str]:
    spec = pack["kinds"][kind]
    return VALIDATORS[spec["validator"]](spec["label"], name, data, pack["blocks"].get("blocks", {}))


def validate_kinds(kinds) -> list[str]:
    if not isinstance(kinds, dict) or not kinds:
        return ["kinds 必须是非空对象"]
    errs: list[str] = []
    keys: set = set()
    orders: set = set()
    recipes = 0
    for name, spec in kinds.items():
        where = f"部件种类 {name}"
        if not isinstance(name, str) or not ID.match(name) or name in RESERVED_DIRS:
            errs.append(f"{where}：名字不合法或是保留名 {sorted(RESERVED_DIRS)}")
        if not isinstance(spec, dict):
            errs.append(f"{where}：必须是对象")
            continue
        for f in ("label", "ref_key", "role", "validator"):
            if not isinstance(spec.get(f), str) or not spec[f]:
                errs.append(f"{where}：缺少字符串 {f}")
        rk = spec.get("ref_key")
        if isinstance(rk, str) and rk:
            if not REF_KEY.match(rk):
                errs.append(f"{where}：ref_key {rk!r} 只能用小写字母、数字、下划线，且以字母开头")
            elif rk in FIXED_REF_KEYS or rk in OPTIONAL_EXTRA or rk == "ref":
                errs.append(f"{where}：ref_key {rk!r} 是保留字段")
            elif rk in keys:
                errs.append(f"{where}：ref_key {rk!r} 重复")
            keys.add(rk)
        if spec.get("validator") not in VALIDATORS:
            errs.append(f"{where}：validator 必须是 {sorted(VALIDATORS)} 之一，实际是 {spec.get('validator')!r}")
        if not isinstance(spec.get("required"), bool):
            errs.append(f"{where}：required 必须是 true 或 false")
        role = spec.get("role")
        if role == "recipe":
            recipes += 1
            if spec.get("validator") != "fragments":
                errs.append(f"{where}：recipe 种类的 validator 必须是 fragments")
        elif role == "values":
            o = spec.get("order")
            if not isinstance(o, int) or isinstance(o, bool):
                errs.append(f"{where}：values 种类必须有整数 order")
            elif o in orders:
                errs.append(f"{where}：order {o} 与其他种类重复")
            else:
                orders.add(o)
            if spec.get("validator") == "fragments":
                errs.append(f"{where}：values 种类不能用 fragments 校验器")
        elif isinstance(role, str):
            errs.append(f"{where}：role 必须是 recipe 或 values，实际是 {role!r}")
    if recipes != 1:
        errs.append(f"必须恰好有一个 role 为 recipe 的种类，实际有 {recipes} 个")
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


# ---------------------------------------------------------------- 参考条目检查与渲染

def check_ref(ref: dict, type_: dict, pack: dict) -> list[str]:
    """参考条目本身的问题：未知字段、值类型。"""
    errs: list[str] = []
    when_names = {f["when"] for f in type_["fragments"] if f.get("when")}
    text_names = {n.split(".")[0] for f in type_["fragments"] for n in SLOT.findall(f["text"])}
    allowed = reserved_keys(pack) | text_names | when_names | OPTIONAL_EXTRA
    reserved = reserved_keys(pack)
    for k, v in ref.items():
        if k in reserved:
            continue
        if k not in allowed:
            errs.append(f"未知字段 {k!r}（可能拼错）")
        elif k in when_names and k not in text_names:
            # 纯开关：必须是布尔值，字符串 "false" 会被当成真
            if not isinstance(v, bool):
                errs.append(f"{k} 必须是 true 或 false，实际是 {v!r}")
        elif not isinstance(v, str):
            errs.append(f"{k} 必须是字符串，实际是 {type(v).__name__} {v!r}（比例、百分比、尺寸要加引号）")
    return errs


def _lookup(ctx: dict, dotted: str):
    cur = ctx
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def render_ref(ref_id: str, ref: dict, pack: dict, library: Path, overrides: dict | None = None,
               overlay: dict | None = None) -> str:
    """overrides：{ref_key: 名字}，临时换掉参考条目里指定的部件，例如 {"palette": "teal-pink"}。"""
    overrides = overrides or {}
    unknown = set(overrides) - set(ref_keys(pack))
    if unknown:
        raise KitError(f"不认识的部件字段：{sorted(unknown)}，可用的是 {sorted(ref_keys(pack))}")
    names: dict = {}
    chosen: dict = {}
    for kind, spec in pack["kinds"].items():
        key = spec["ref_key"]
        name = overrides.get(key) or ref.get(key)
        if not name:
            if spec["required"]:
                raise KitError(f"{ref_id}：缺少 {key}")
            continue
        if not isinstance(name, str):
            raise KitError(f"{ref_id}：{key} 必须是名字（字符串），实际是 {name!r}")
        names[kind] = name
        chosen[kind] = resolve(pack, kind, name, library, overlay)
    type_ = chosen[recipe_kind(pack)]

    errs = check_ref(ref, type_, pack)
    ctx: dict = {}
    for kind in value_kinds(pack):
        if kind in chosen:
            errs += run_validator(pack, kind, names[kind], chosen[kind])
            ctx.update(chosen[kind])
    ctx.update({k: v for k, v in ref.items() if k not in reserved_keys(pack)})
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


def render(ref_id: str, overrides: dict | None = None, library: Path | None = None) -> str:
    lib = library or library_root()
    pack = load_pack()
    return render_ref(ref_id, find_ref(pack, ref_id, lib), pack, lib, overrides)


# ---------------------------------------------------------------- 内容包与个人库校验

def validate_ref(ref_id: str, ref: dict, pack: dict, library: Path) -> list[str]:
    try:
        render_ref(ref_id, ref, pack, library)
    except KitError as e:
        return [str(e)]
    return []


def validate_pack(pack: dict, library: Path) -> list[str]:
    errs = validate_kinds(pack.get("kinds"))
    if errs:
        return errs
    errs += validate_blocks(pack["blocks"])
    for kind in pack["kinds"]:
        for n, data in pack["parts"].get(kind, {}).items():
            errs += run_validator(pack, kind, n, data)
    if errs:
        return errs
    for rid, ref in pack["refs"].items():
        errs += validate_ref(rid, ref, pack, library)
    return errs


def validate_library(pack: dict, library: Path) -> list[str]:
    errs: list[str] = []
    for kind in pack["kinds"]:
        d = library / kind
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                if p.name.startswith("."):
                    continue
                try:
                    errs += run_validator(pack, kind, p.stem, read_json(p))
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
