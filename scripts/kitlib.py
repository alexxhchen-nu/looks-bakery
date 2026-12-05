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


# 输出全是中文：Windows 上管道或重定向时默认编码是 cp1252，会在打印时崩溃，所以统一成 UTF-8。
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

SKILL_ROOT = Path(__file__).resolve().parent.parent
PACK_SRC = SKILL_ROOT / "assets" / "pack" / "src"
PACK_DIST = SKILL_ROOT / "assets" / "pack" / "dist" / "pack.json"
GOLDEN_SHIPPED = SKILL_ROOT / "evals" / "golden"
SPEC_VERSION = 2

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLOT = re.compile(r"\{\{([\w.]+)\}\}")
ID = re.compile(r"\w(?:[\w.-]*[\w-])?\Z")  # \Z：不接受结尾换行；末尾不能是点
REF_KEY = re.compile(r"^[a-z][a-z0-9_]*$")
FIXED_REF_KEYS = {"image", "status", "source", "id"}
OPTIONAL_EXTRA = {"avoid_extra"}
RESERVED_DIRS = {"refs", "golden"}
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
RESERVED_CLI = {"library", "list", "help", "ref_id", "ref"}  # 不能当 ref_key：会和命令行选项冲突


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


def legacy_hint(library: Path) -> str | None:
    """旧版默认库 ~/looks-bakery-library 还在、新位置还没有时，提示迁移；显式设置了环境变量就不提示。"""
    if os.environ.get("LOOKS_BAKERY_LIBRARY") or os.environ.get("LOOKS_BAKERY_HOME"):
        return None
    old = Path.home() / "looks-bakery-library"
    if not library.exists() and old.is_dir():
        return (f"发现旧位置的库 {old}，当前使用的是 {library}。"
                f"请把旧库复制到新位置，或设置 LOOKS_BAKERY_LIBRARY 指向旧库。")
    return None


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise KitError(f"{path} 不是合法 JSON：{e}") from e
    except (OSError, UnicodeDecodeError) as e:
        raise KitError(f"无法读取 {path}：{e}") from e


def read_object(path: Path) -> dict:
    data = read_json(path)
    if not isinstance(data, dict):
        raise KitError(f"{path} 必须是 JSON 对象，实际是 {type(data).__name__}")
    return data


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


def valid_id(name) -> bool:
    return isinstance(name, str) and bool(ID.match(name)) and name.split(".")[0].upper() not in WIN_RESERVED


def _check_id(name, what: str) -> str:
    if not valid_id(name):
        raise KitError(f"{what}的名字不合法：{name!r}（用字母、数字、下划线、连字符，中间可有点；不能以点结尾，不能是 Windows 保留名）")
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
        return read_object(p)
    if name in pack["parts"].get(kind, {}):
        return pack["parts"][kind][name]
    raise KitError(f"找不到{label} {name!r}")


def find_ref(pack: dict, ref_id: str, library: Path) -> dict:
    _check_id(ref_id, "参考")
    p = library / "refs" / ref_id / "ref.json"
    if p.exists():
        return read_object(p)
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

# ---------------------------------------------------------------- 比例与区域（版式数据）

RATIO_TOLERANCE = 0.10  # 参考条目的画幅和版式声明的比例，相对差别在 10% 以内算符合


def parse_ratio(text):
    """'9:16'、'1:2.09' -> 宽/高（浮点数）。不合法返回 None。比例就是比例，不带名字或平台。"""
    if not isinstance(text, str):
        return None
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s*", text)
    if not m or float(m.group(1)) <= 0 or float(m.group(2)) <= 0:
        return None
    return float(m.group(1)) / float(m.group(2))


def ratio_errors(ratio, supported) -> list[str]:
    if not supported or ratio is None:
        return []
    value = parse_ratio(ratio)
    if value is None:
        return [f"ratio {ratio!r} 不是比例，应写成 宽:高，例如 9:16"]
    if any(abs(value - parse_ratio(s)) / parse_ratio(s) <= RATIO_TOLERANCE for s in supported):
        return []
    return [f"画幅 {ratio} 不在这个版式支持的比例内：{', '.join(supported)}（允许相差 {int(RATIO_TOLERANCE * 100)}%）"]


def _bbox_errors(where: str, bb) -> list[str]:
    if (not isinstance(bb, list) or len(bb) != 4
            or any(isinstance(v, bool) or not isinstance(v, int) for v in bb)):
        return [f"{where}：bbox 必须是 4 个整数 [y_min, x_min, y_max, x_max]"]
    y0, x0, y1, x1 = bb
    if not (0 <= y0 < y1 <= 1000 and 0 <= x0 < x1 <= 1000):
        return [f"{where}：bbox {bb} 必须在 0–1000 之内，且小的在前（先 y 后 x）"]
    return []


def validate_regions(where: str, regions) -> list[str]:
    if not isinstance(regions, dict) or not regions:
        return [f"{where}：regions 必须是非空对象"]
    errs: list[str] = []
    for rid, r in regions.items():
        w = f"{where} 区域 {rid}"
        if not isinstance(rid, str) or not REF_KEY.match(rid):
            errs.append(f"{w}：区域名只能用小写字母、数字、下划线，且以字母开头")
        if not isinstance(r, dict) or set(r) != {"role", "bbox"}:
            errs.append(f"{w}：必须恰好有 role 和 bbox")
            continue
        if not isinstance(r["role"], str) or not r["role"]:
            errs.append(f"{w}：role 必须是非空字符串")
        errs += _bbox_errors(w, r["bbox"])
    return errs


def ref_region_errors(over, defined: dict) -> list[str]:
    """参考条目里的 regions 只能改类型已定义区域的 bbox。"""
    if not isinstance(over, dict):
        return ["regions 必须是对象，形如 {区域名: {bbox: [...]}}"]
    errs: list[str] = []
    for rid, r in over.items():
        if rid not in defined:
            errs.append(f"regions 里的 {rid!r} 不是这个类型定义的区域（可用：{', '.join(defined) or '无'}）")
        elif not isinstance(r, dict) or set(r) != {"bbox"}:
            errs.append(f"regions.{rid} 只能写 bbox")
        else:
            errs += _bbox_errors(f"regions.{rid}", r["bbox"])
    return errs


def merge_regions(base, over) -> dict:
    out = {rid: {"role": r["role"], "bbox": list(r["bbox"])} for rid, r in (base or {}).items()}
    for rid, r in (over or {}).items():
        if rid in out and isinstance(r, dict) and not _bbox_errors("", r.get("bbox")):
            out[rid]["bbox"] = list(r["bbox"])
    return out


def place_words(bbox) -> str:
    """把区域的位置说成人话：整个画面、画面左侧、画面上半部分、画面左上角……"""
    y0, x0, y1, x1 = bbox
    full_h, full_v = (x1 - x0) >= 800, (y1 - y0) >= 800
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    h = None if full_h else ("左" if cx < 400 else "右" if cx > 600 else "中")
    v = None if full_v else ("上" if cy < 400 else "下" if cy > 600 else "中")
    if h is None and v is None:
        return "整个画面"
    if v is None:
        return {"左": "画面左侧", "右": "画面右侧", "中": "画面中间一列"}[h]
    if h is None:
        return {"上": "画面上半部分", "下": "画面下半部分", "中": "画面中间一带"}[v]
    if h == "中" and v == "中":
        return "画面中央"
    return f"画面{h}{v}角" if "中" not in (h, v) else f"画面{v if h == '中' else h}侧中部"


def region_values(regions: dict) -> dict:
    """每个区域派生出可以写进文字的值：height、width、top、bottom、left、right、cx、cy（百分比）、
    area（占整个画面的面积百分比）、place（位置说成人话）。"""
    def pct(v):
        return f"{round(v / 10)}%"
    out = {}
    for rid, r in regions.items():
        y0, x0, y1, x1 = r["bbox"]
        out[rid] = {"role": r["role"], "height": pct(y1 - y0), "width": pct(x1 - x0), "top": pct(y0),
                    "bottom": pct(y1), "left": pct(x0), "right": pct(x1), "cx": pct((x0 + x1) / 2),
                    "cy": pct((y0 + y1) / 2), "area": f"{round((y1 - y0) * (x1 - x0) / 10000)}%",
                    "place": place_words(r["bbox"])}
    return out


def type_extra_errors(label: str, name: str, t: dict) -> list[str]:
    """类型文件里可选的版式数据：ratios、regions、slot_defaults。"""
    where = f"{label} {name}"
    errs: list[str] = []
    if "ratios" in t:
        rs = t["ratios"]
        if not isinstance(rs, list) or not rs or any(parse_ratio(r) is None for r in rs):
            errs.append(f"{where}：ratios 必须是非空列表，每项写成 宽:高，例如 9:16")
    if "regions" in t:
        errs += validate_regions(where, t["regions"])
    if "slot_defaults" in t:
        sd = t["slot_defaults"]
        if not isinstance(sd, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in sd.items()):
            errs.append(f"{where}：slot_defaults 必须是 {{槽位: 文字}}")
        elif sd and "regions" not in t:
            errs.append(f"{where}：slot_defaults 需要 regions")
    return errs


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
    errs += type_extra_errors(label, name, t)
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
        if not valid_id(name) or name in RESERVED_DIRS:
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
            elif rk in FIXED_REF_KEYS or rk in OPTIONAL_EXTRA or rk in RESERVED_CLI:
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
    """参考条目本身的问题：未知字段、值类型、区域、画幅。"""
    errs: list[str] = []
    when_names = {f["when"] for f in type_["fragments"] if f.get("when")}
    text_names = {n.split(".")[0] for f in type_["fragments"] for n in SLOT.findall(f["text"])}
    allowed = reserved_keys(pack) | text_names | when_names | OPTIONAL_EXTRA
    if type_.get("regions"):
        allowed.add("regions")
    reserved = reserved_keys(pack)
    for k, v in ref.items():
        if k in reserved:
            continue
        if k not in allowed:
            errs.append(f"未知字段 {k!r}（可能拼错）")
        elif k == "regions":
            errs += ref_region_errors(v, type_.get("regions") or {})
        elif k in when_names and k not in text_names:
            # 纯开关：必须是布尔值，字符串 "false" 会被当成真
            if not isinstance(v, bool):
                errs.append(f"{k} 必须是 true 或 false，实际是 {v!r}")
        elif not isinstance(v, str):
            errs.append(f"{k} 必须是字符串，实际是 {type(v).__name__} {v!r}（比例、百分比、尺寸要加引号）")
    errs += ratio_errors(ref.get("ratio"), type_.get("ratios"))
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
    recipe = recipe_kind(pack)
    type_ = chosen[recipe]
    recipe_errs = run_validator(pack, recipe, names[recipe], type_)
    if recipe_errs:
        raise KitError(f"{ref_id}：" + "；".join(recipe_errs))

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
    regions = merge_regions(type_.get("regions"), ref.get("regions") if isinstance(ref.get("regions"), dict) else None)
    if regions:
        ctx["region"] = region_values(regions)
        for slot, template in (type_.get("slot_defaults") or {}).items():
            if ctx.get(slot) is None:
                ctx[slot] = SLOT.sub(lambda m: str(_lookup(ctx, m.group(1)) or ""), template)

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
                ref = read_object(rp)
            except KitError as e:
                errs.append(str(e))
                continue
            errs += validate_ref(d.name, ref, pack, library)
            img = ref.get("image")
            if img is not None and (not isinstance(img, str) or not ID.match(img)):
                errs.append(f"{d.name}：image {img!r} 不是合法的文件名")
            elif isinstance(img, str) and not (d / img).is_file():
                errs.append(f"{d.name}：声明了 image {img!r}，但文件不存在")
    return errs


def golden_targets(pack: dict, library: Path) -> list[tuple[str, Path]]:
    """(参考 id, 标准结果文件)。个人库里的参考优先：同名时只用个人库的标准结果，不再混用包里的。"""
    lib_ids: set = set()
    from_library: list[tuple[str, Path]] = []
    refs_dir = library / "refs"
    if refs_dir.is_dir():
        for d in sorted(refs_dir.iterdir()):
            if not d.name.startswith(".") and (d / "ref.json").exists():
                lib_ids.add(d.name)
                from_library.append((d.name, library / "golden" / f"{d.name}.txt"))
    shipped = [(rid, GOLDEN_SHIPPED / f"{rid}.txt") for rid in sorted(pack["refs"]) if rid not in lib_ids]
    return shipped + from_library
