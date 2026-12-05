"""受控写入个人库：生成计划 → 校验 / dry-run → 批准 → 执行 → 记录状态。运行时只用标准库。

只有这个脚本会新增、覆盖、删除个人库里的参考和各种部件。渲染和校验只读。
用法：
  python scripts/plan.py create 请求.json [--library 目录] [--out 计划.json]
  python scripts/plan.py validate 计划.json [--library 目录]        只读 dry-run，打印将发生的变化和计划摘要
  python scripts/plan.py apply 计划.json --approved-digest 摘要 [--library 目录]
  python scripts/plan.py trash [--library 目录]                       只读，列出 .trash 里可恢复的备份

请求文件：
  {"operations": [
     {"action": "add_ref", "name": "我的参考", "data": {...}, "image": "图片路径（可选）"},
     {"action": "replace_ref", "name": "已有参考", "data": {...}},
     {"action": "delete_ref", "name": "旧参考"},
     {"action": "add_palette", "name": "...", "data": {...}},
     {"action": "restore_ref", "name": "旧参考", "from": "<.trash 条目名，用 trash 命令列出>"}]}
动作是 <add|replace|delete|restore>_<对象>。对象是 ref，或 kinds.yml 里登记的任一种部件的 ref_key（例如 palette、style、type）。
restore 把备份复制回库（备份保留不动）；目标已存在时，现有版本先移到 .trash。恢复的内容写进计划，所以批准的摘要覆盖它。

安全约定：
  - 覆盖和删除前，旧版本先移到 <库>/.trash/，不做永久删除。
  - 批准的是计划摘要。计划在批准后有任何变化，apply 会拒绝。
  - 计划无效或前置状态不符时，零写入。
  - 运行状态单独记在 <计划>.run-state.json，中断后重新运行 apply 只继续未完成的操作。
注意：摘要只能证明“执行的就是批准的那份计划”，不能证明有人批准过；批准这一步由使用者（或代为询问的 Agent）负责。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
from kitlib import KitError  # noqa: E402

SCHEMA_VERSION = 1
VERBS = ("add", "replace", "delete", "restore")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
REQUEST_OP_KEYS = {"action", "name", "data", "image", "from"}
OP_KEYS = {"id", "action", "target", "data", "image", "preconditions"}


def action_table(pack: dict) -> dict:
    """动作名 -> (动词, 目标种类)。参考的目标种类是 "refs"，其余来自 kinds.yml。"""
    table = {}
    for verb in VERBS:
        table[f"{verb}_ref"] = (verb, "refs")
        for kind, spec in pack["kinds"].items():
            table[f"{verb}_{spec['ref_key']}"] = (verb, kind)
    return table


def _json_bytes(obj) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _canon(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    return sha_bytes(p.read_bytes())


def target_path(lib: Path, kind: str, name: str) -> Path:
    return lib / "refs" / name / "ref.json" if kind == "refs" else lib / kind / f"{name}.json"


def target_sha(lib: Path, kind: str, name: str):
    p = target_path(lib, kind, name)
    return sha_file(p) if p.is_file() else None


def _replace(src: Path, dst: Path) -> None:
    """os.replace，遇到 Windows 上杀毒或索引程序短暂占用目录（PermissionError）时重试几次。"""
    for attempt in range(6):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    _replace(tmp, path)


def plan_digest(plan: dict) -> str:
    return sha_bytes(_canon({k: plan.get(k) for k in ("schema_version", "library", "operations")}))


# ---------------------------------------------------------------- 生成计划

def _describe_image(src, where: str) -> dict:
    if not isinstance(src, str) or not src:
        raise KitError(f"{where}：image 必须是文件路径")
    p = Path(src).expanduser()
    if not p.is_file():
        raise KitError(f"{where}：图片不存在：{p}")
    ext = p.suffix.lower()
    if ext not in IMAGE_EXT:
        raise KitError(f"{where}：图片格式必须是 {sorted(IMAGE_EXT)}，实际是 {ext!r}")
    size = p.stat().st_size
    if size > MAX_IMAGE_BYTES:
        raise KitError(f"{where}：图片 {size} 字节，超过 {MAX_IMAGE_BYTES} 字节上限")
    return {"source": str(p.resolve()), "sha256": sha_file(p), "dest": f"image{ext}"}


def trash_entries(library: Path) -> list[dict]:
    """.trash 里的备份条目，旧的在前。只读。"""
    root = library / ".trash"
    out = []
    if root.is_dir():
        for d in sorted((x for x in root.iterdir() if x.is_dir()), key=lambda x: (x.stat().st_mtime, x.name)):
            mp = d / ".meta.json"
            meta = kitlib.read_json(mp) if mp.is_file() else {}
            out.append({"entry": d.name, "kind": meta.get("kind"), "name": meta.get("name"),
                        "files": sorted(p.name for p in d.iterdir() if p.name != ".meta.json")})
    return out


def _fill_restore(op: dict, entry, library: Path, kind: str, name: str, where: str) -> None:
    """恢复操作：内容和图片都从 .trash 备份里读出来，写进计划，所以批准的摘要覆盖了将要恢复的全部内容。"""
    if not isinstance(entry, str) or not entry or entry != Path(entry).name or entry.startswith("."):
        raise KitError(f"{where}：from 必须是 .trash 里的备份条目名（用 plan.py trash 列出）")
    d = _inside(library, library / ".trash" / entry)
    if not d.is_dir():
        raise KitError(f"{where}：找不到备份 {entry!r}（用 plan.py trash 列出）")
    mp = d / ".meta.json"
    if mp.is_file():
        meta = kitlib.read_json(mp)
        if meta.get("kind") != kind or meta.get("name") != name:
            raise KitError(f"{where}：备份 {entry} 保存的是 {meta.get('kind')}/{meta.get('name')}，"
                           f"和要恢复的 {kind}/{name} 不符")
    src = d / name / "ref.json" if kind == "refs" else d / f"{name}.json"
    if not src.is_file():
        raise KitError(f"{where}：备份 {entry} 里没有 {name}")
    data = kitlib.read_json(src)
    if not isinstance(data, dict):
        raise KitError(f"{where}：备份里的内容不是对象")
    op["data"] = data
    if kind == "refs" and data.get("image"):
        img = d / name / str(data["image"])
        if not img.is_file():
            raise KitError(f"{where}：备份里缺少图片 {data['image']!r}")
        op["image"] = _describe_image(str(img), where)
        op["data"]["image"] = op["image"]["dest"]


def create_plan(request, library: Path, pack: dict) -> dict:
    table = action_table(pack)
    ops_in = request.get("operations") if isinstance(request, dict) else None
    if not isinstance(ops_in, list) or not ops_in:
        raise KitError("请求必须包含非空的 operations 列表")
    ops = []
    for i, o in enumerate(ops_in, 1):
        where = f"operations[{i}]"
        if not isinstance(o, dict):
            raise KitError(f"{where} 必须是对象")
        extra = set(o) - REQUEST_OP_KEYS
        if extra:
            raise KitError(f"{where} 有未知字段：{sorted(extra)}")
        action = o.get("action")
        if action not in table:
            raise KitError(f"{where}：action 必须是 {sorted(table)} 之一，实际是 {action!r}")
        name = o.get("name")
        kitlib._check_id(name, where)
        verb, kind = table[action]
        op = {"id": f"op-{i}", "action": action, "target": {"kind": kind, "name": name},
              "data": None, "image": None, "preconditions": {"sha256": target_sha(library, kind, name)}}
        if "from" in o and verb != "restore":
            raise KitError(f"{where}：只有恢复操作可以带 from")
        if verb == "restore":
            if "data" in o or "image" in o:
                raise KitError(f"{where}：恢复操作不能带 data 或 image，内容来自 .trash 里的备份")
            _fill_restore(op, o.get("from"), library, kind, name, where)
        elif verb == "delete":
            if "data" in o or "image" in o:
                raise KitError(f"{where}：删除操作不能带 data 或 image")
        else:
            data = o.get("data")
            if not isinstance(data, dict):
                raise KitError(f"{where}：{action} 需要对象类型的 data")
            try:
                op["data"] = json.loads(json.dumps(data))
            except (TypeError, ValueError) as e:
                raise KitError(f"{where}：data 不是合法 JSON 数据：{e}") from e
            if o.get("image") is not None:
                if kind != "refs":
                    raise KitError(f"{where}：只有参考可以带图片")
                op["image"] = _describe_image(o["image"], where)
                op["data"]["image"] = op["image"]["dest"]
        ops.append(op)
    return {"schema_version": SCHEMA_VERSION, "library": str(library.resolve()), "operations": ops}


# ---------------------------------------------------------------- 校验与 dry-run

def _shape_errors(op, idx: int, table: dict) -> list[str]:
    where = f"第 {idx} 个操作"
    if not isinstance(op, dict) or set(op) != OP_KEYS:
        return [f"{where}：字段必须恰好是 {sorted(OP_KEYS)}"]
    errs = []
    if op["id"] != f"op-{idx}":
        errs.append(f"{where}：id 必须是 op-{idx}（按顺序编号，不接受别的写法）")
    if op["action"] not in table:
        return errs + [f"{where}：action {op['action']!r} 不合法"]
    verb, kind = table[op["action"]]
    t = op["target"]
    if not isinstance(t, dict) or t.get("kind") != kind or not isinstance(t.get("name"), str):
        return errs + [f"{where}：target 和 action 不匹配"]
    try:
        kitlib._check_id(t["name"], where)
    except KitError as e:
        errs.append(str(e))
    pre = op["preconditions"]
    if not isinstance(pre, dict) or not (pre.get("sha256") is None or isinstance(pre.get("sha256"), str)):
        errs.append(f"{where}：preconditions.sha256 必须是字符串或 null")
    if verb == "delete":
        if op["data"] is not None or op["image"] is not None:
            errs.append(f"{where}：删除操作不能带 data 或 image")
    elif not isinstance(op["data"], dict):
        errs.append(f"{where}：需要对象类型的 data")
    img = op["image"]
    if img is not None and (not isinstance(img, dict) or set(img) != {"source", "sha256", "dest"}):
        errs.append(f"{where}：image 字段不合法")
    return errs


def _require_wellformed(plan, pack: dict) -> None:
    """在读取任何 id 或路径之前，先确认计划的每个操作结构合法，否则直接拒绝。"""
    ops = plan.get("operations") if isinstance(plan, dict) else None
    if not isinstance(ops, list) or not ops:
        raise KitError("不是合法计划：operations 必须是非空列表。未写入任何内容。")
    table = action_table(pack)
    errs = [e for i, op in enumerate(ops, 1) for e in _shape_errors(op, i, table)]
    if errs:
        raise KitError("计划格式不合法，未写入任何内容：\n- " + "\n- ".join(errs))


def validate_plan(plan, pack: dict, library: Path, done=frozenset()):
    """只读。返回 (错误列表, dry-run 报告行)。done 里的操作已经执行过，不再检查前置状态。"""
    errs: list[str] = []
    report: list[str] = []
    if not isinstance(plan, dict) or plan.get("schema_version") != SCHEMA_VERSION:
        return [f"不是合法计划（schema_version 必须是 {SCHEMA_VERSION}）"], report
    if str(Path(str(plan.get("library", ""))).resolve()) != str(library.resolve()):
        errs.append(f"计划针对的库是 {plan.get('library')!r}，当前库是 {str(library.resolve())!r}")
    ops = plan.get("operations")
    if not isinstance(ops, list) or not ops:
        return errs + ["operations 必须是非空列表"], report

    table = action_table(pack)
    seen_ids: set = set()
    seen_targets: set = set()
    overlay: dict = {kind: {} for kind in pack["kinds"]}
    ref_after: dict = {}
    pending = []
    for idx, op in enumerate(ops, 1):
        shape = _shape_errors(op, idx, table)
        if shape:
            errs += shape
            continue
        if op["id"] in seen_ids:
            errs.append(f"操作 id 重复：{op['id']}")
        seen_ids.add(op["id"])
        kind, name = op["target"]["kind"], op["target"]["name"]
        if (kind, name) in seen_targets:
            errs.append(f"{op['id']}：同一个计划里有多个操作针对 {kind}/{name}")
        seen_targets.add((kind, name))
        if op["id"] in done:
            report.append(f"{op['id']}：{op['action']} {name}（已完成，跳过）")
            continue
        pending.append(op)

    for op in pending:
        oid, action = op["id"], op["action"]
        verb, kind = table[action]
        name = op["target"]["name"]
        label = "参考" if kind == "refs" else pack["kinds"][kind]["label"]
        cur = target_sha(library, kind, name)
        if cur != op["preconditions"]["sha256"]:
            errs.append(f"{oid}：{label} {name} 的当前状态和计划生成时不同（计划已过期，请重新生成）")
            continue
        if verb == "add" and cur is not None:
            errs.append(f"{oid}：{label} {name} 已存在，不能新增")
            continue
        if verb in ("replace", "delete") and cur is None:
            errs.append(f"{oid}：{label} {name} 不存在，不能{'覆盖' if verb == 'replace' else '删除'}")
            continue

        if verb == "delete":
            report.append(f"{oid}：删除{label} {name}（移到 .trash，可恢复）")
            if kind == "refs":
                ref_after[name] = None
            else:
                overlay[kind][name] = None
            continue

        data = op["data"]
        img = op["image"]
        if img:
            src = Path(img["source"])
            if not src.is_file():
                errs.append(f"{oid}：图片不存在：{src}")
            elif sha_file(src) != img["sha256"]:
                errs.append(f"{oid}：图片在计划生成后被改动：{src}")
            if not kitlib.ID.match(img["dest"]) or Path(img["dest"]).suffix.lower() not in IMAGE_EXT:
                errs.append(f"{oid}：图片目标名不合法：{img['dest']!r}")
            if data.get("image") != img["dest"]:
                errs.append(f"{oid}：data.image 必须等于 {img['dest']!r}")
        declared = data.get("image") if kind == "refs" else None
        if kind == "refs" and declared is not None and not img:
            if not isinstance(declared, str) or not kitlib.ID.match(declared) or \
                    Path(declared).suffix.lower() not in IMAGE_EXT:
                errs.append(f"{oid}：data.image {declared!r} 不是合法的图片文件名")
            elif verb == "add" or not (library / "refs" / name / declared).is_file():
                errs.append(f"{oid}：声明了 image {declared!r}，但没有提供图片")

        word = {"add": "新增", "restore": "从备份恢复", "replace": "覆盖"}[verb]
        overwrites = verb == "replace" or (verb == "restore" and cur is not None)
        if kind == "refs":
            ref_after[name] = data
            line = f"{oid}：{word}参考 {name}"
            if img:
                line += f"，复制图片 {img['dest']}"
            if overwrites:
                old = kitlib.read_json(target_path(library, kind, name))
                changed = sorted(k for k in set(old) | set(data) if old.get(k) != data.get(k))
                line += f"（现有版本先备份到 .trash；变化的字段：{', '.join(changed) or '无'}）"
                if "image" in old and not data.get("image") and not img:
                    line += "；旧图片会随旧版本移到 .trash"
            report.append(line)
        else:
            errs += [f"{oid}：{e}" for e in kitlib.run_validator(pack, kind, name, data)]
            overlay[kind][name] = data
            report.append(f"{oid}：{word}{label} {name}" + ("（现有版本先备份到 .trash）" if overwrites else ""))

    # 模拟计划完成后的状态，检查每个新数据能渲染、没有被误伤的参考
    for name, data in ref_after.items():
        if data is None:
            continue
        try:
            kitlib.render_ref(name, data, pack, library, overlay=overlay)
        except KitError as e:
            errs.append(str(e))
    if any(overlay.values()):
        for rid in kitlib.list_refs(pack, library):
            if rid in ref_after:
                continue
            try:
                kitlib.render_ref(rid, kitlib.find_ref(pack, rid, library), pack, library, overlay=overlay)
            except KitError as e:
                errs.append(f"计划会让参考 {rid} 无法渲染：{e}")
    return errs, report


# ---------------------------------------------------------------- 执行

def _inside(library: Path, p: Path) -> Path:
    """所有写入、移动、删除的路径都必须落在个人库内（符号链接指到库外也会被拒绝）。"""
    root = library.resolve()
    rp = p.resolve()
    if rp != root and root not in rp.parents:
        raise KitError(f"路径 {p} 不在个人库内，拒绝操作")
    return p


def _new_trash(trash: Path, op: dict, kind: str) -> None:
    """建立一个备份条目，并记下它备份的是什么，方便之后列出和恢复。"""
    trash.mkdir(parents=True)
    meta = {"kind": kind, "name": op["target"]["name"], "action": op["action"], "op": op["id"]}
    (trash / ".meta.json").write_bytes(_json_bytes(meta))


def _execute_op(op: dict, library: Path, digest: str, pack: dict) -> dict:
    verb, kind = action_table(pack)[op["action"]]
    name = op["target"]["name"]
    tag = f"{digest[:12]}-{op['id']}"
    trash = _inside(library, library / ".trash" / f"{tag}-{int(time.time() * 1000)}")
    if kind == "refs":
        final = _inside(library, library / "refs" / name)
        if verb == "delete":
            _new_trash(trash, op, kind)
            _replace(final, trash / name)
            return {"output_sha256": None, "trash": str(trash)}
        stage = _inside(library, library / "refs" / f".stage-{tag}")
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(parents=True)
        used_trash = False
        try:
            (stage / "ref.json").write_bytes(_json_bytes(op["data"]))
            img = op["image"]
            if img:
                if sha_file(Path(img["source"])) != img["sha256"]:
                    raise KitError("图片在计划生成后被改动")
                shutil.copyfile(img["source"], stage / img["dest"])
                if sha_file(stage / img["dest"]) != img["sha256"]:
                    raise KitError("复制后的图片校验不一致")
            elif op["data"].get("image"):
                shutil.copyfile(final / op["data"]["image"], stage / op["data"]["image"])
            if verb in ("replace", "restore") and final.exists():
                _new_trash(trash, op, kind)
                _replace(final, trash / name)
                used_trash = True
            try:
                _replace(stage, final)
            except BaseException:
                if used_trash:
                    _replace(trash / name, final)
                raise
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        return {"output_sha256": sha_file(final / "ref.json"), "trash": str(trash) if used_trash else None}

    final = _inside(library, library / kind / f"{name}.json")
    if verb == "delete":
        _new_trash(trash, op, kind)
        _replace(final, trash / final.name)
        return {"output_sha256": None, "trash": str(trash)}
    final.parent.mkdir(parents=True, exist_ok=True)
    stage = _inside(library, final.with_name(f".stage-{tag}.json"))
    stage.write_bytes(_json_bytes(op["data"]))
    used_trash = False
    try:
        if verb in ("replace", "restore") and final.exists():
            _new_trash(trash, op, kind)
            _replace(final, trash / final.name)
            used_trash = True
        try:
            _replace(stage, final)
        except BaseException:
            if used_trash:
                _replace(trash / final.name, final)
            raise
    finally:
        stage.unlink(missing_ok=True)
    return {"output_sha256": sha_file(final), "trash": str(trash) if used_trash else None}


def _output_ok(op: dict, entry: dict, library: Path, pack: dict) -> bool:
    verb, kind = action_table(pack)[op["action"]]
    name = op["target"]["name"]
    if verb == "delete":
        return not (library / "refs" / name).exists() if kind == "refs" else not target_path(library, kind, name).exists()
    p = target_path(library, kind, name)
    if not p.is_file() or sha_file(p) != entry.get("output_sha256"):
        return False
    img = op.get("image")
    return not img or ((library / "refs" / name / img["dest"]).is_file()
                       and sha_file(library / "refs" / name / img["dest"]) == img["sha256"])


def state_path_for(plan_path: Path) -> Path:
    return plan_path.with_name(plan_path.stem + ".run-state.json")


def load_state(path: Path, digest: str) -> dict:
    if not path.exists():
        return {"plan_digest": digest, "ops": {}}
    state = kitlib.read_object(path)
    if state.get("plan_digest") != digest:
        raise KitError(f"{path} 记录的是另一份计划，拒绝继续")
    if not isinstance(state.get("ops"), dict):
        raise KitError(f"{path} 的 ops 必须是对象，拒绝继续")
    return state


def verified_done(plan: dict, state: dict, library: Path, pack: dict) -> set:
    done = set()
    for op in plan["operations"]:
        entry = state["ops"].get(op["id"])
        if entry and entry.get("status") == "done":
            if not _output_ok(op, entry, library, pack):
                raise KitError(f"{op['id']} 记录为已完成，但库里的实际状态不一致，拒绝继续；请检查 {library}")
            done.add(op["id"])
    return done


def reconcile(plan: dict, done: set, library: Path, pack: dict) -> dict:
    """找出“已经写入库、但状态文件还没来得及记录”的操作（执行后、记状态前崩溃）。
    新增/替换：库里的结果和计划要写的内容逐字节一致。删除：目标已不在，并且 .trash 里有本计划本操作留下的备份。
    所以不会把别的改动当成已完成。只读。"""
    table = action_table(pack)
    digest = plan_digest(plan)
    found: dict = {}
    for op in plan["operations"]:
        if op["id"] in done:
            continue
        verb, kind = table[op["action"]]
        name = op["target"]["name"]
        pre = op["preconditions"]["sha256"]
        if verb == "delete":
            present = (library / "refs" / name).exists() if kind == "refs" else target_path(library, kind, name).exists()
            backups = sorted((library / ".trash").glob(f"{digest[:12]}-{op['id']}-*")) if (library / ".trash").is_dir() else []
            if pre is not None and not present and backups:
                found[op["id"]] = {"output_sha256": None, "trash": str(backups[-1])}
            continue
        p = target_path(library, kind, name)
        expected = sha_bytes(_json_bytes(op["data"]))
        if pre == expected or not p.is_file() or sha_file(p) != expected:
            continue
        img = op["image"]
        if img:
            ip = library / "refs" / name / img["dest"]
            if not ip.is_file() or sha_file(ip) != img["sha256"]:
                continue
        found[op["id"]] = {"output_sha256": expected, "trash": None}
    return found


def apply_plan(plan_path: Path, approved_digest: str, pack: dict, library: Path) -> list[str]:
    plan = kitlib.read_object(plan_path)
    digest = plan_digest(plan)
    if approved_digest != digest:
        raise KitError("批准的摘要和当前计划不一致：计划在批准之后被改动，或批准的是另一份计划。"
                       "请重新运行 validate，确认后用新摘要批准。未写入任何内容。")
    _require_wellformed(plan, pack)
    sp = state_path_for(plan_path)
    state = load_state(sp, digest)
    done = verified_done(plan, state, library, pack)
    reconciled = reconcile(plan, done, library, pack)
    done |= set(reconciled)
    errs, _ = validate_plan(plan, pack, library, done)
    if errs:
        raise KitError("计划校验未通过，未写入任何内容：\n- " + "\n- ".join(errs))
    if reconciled:
        for oid, out in reconciled.items():
            state["ops"][oid] = {"status": "done", "reconciled": True, **out}
        atomic_write(sp, _json_bytes(state))
    results = []
    for op in plan["operations"]:
        if op["id"] in reconciled:
            results.append(f"{op['id']}：上次中断前已写入，已补记为完成")
            continue
        if op["id"] in done:
            results.append(f"{op['id']}：此前已完成，跳过")
            continue
        try:
            out = _execute_op(op, library, digest, pack)
        except Exception as e:
            state["ops"][op["id"]] = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
            atomic_write(sp, _json_bytes(state))
            raise KitError(f"{op['id']} 执行失败：{e}。此前已完成的操作保留；"
                           f"修复原因后用同样的命令重新运行 apply，只会继续未完成的操作。") from e
        state["ops"][op["id"]] = {"status": "done", **out}
        atomic_write(sp, _json_bytes(state))
        extra = f"（旧版本在 {out['trash']}）" if out.get("trash") else ""
        results.append(f"{op['id']}：{op['action']} {op['target']['name']} 完成{extra}")
    return results


# ---------------------------------------------------------------- 命令行

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("request", type=Path)
    c.add_argument("--library", type=Path)
    c.add_argument("--out", type=Path)
    v = sub.add_parser("validate")
    v.add_argument("plan", type=Path)
    v.add_argument("--library", type=Path)
    a = sub.add_parser("apply")
    a.add_argument("plan", type=Path)
    a.add_argument("--approved-digest", required=True)
    a.add_argument("--library", type=Path)
    t = sub.add_parser("trash")
    t.add_argument("--library", type=Path)
    args = ap.parse_args(argv)
    lib = args.library or kitlib.library_root()
    hint = kitlib.legacy_hint(lib)
    if hint:
        print(hint, file=sys.stderr)
    try:
        pack = kitlib.load_pack()
        if args.cmd == "create":
            plan = create_plan(kitlib.read_json(args.request), lib, pack)
            digest = plan_digest(plan)
            out = args.out or lib / ".state" / "plans" / f"{digest[:12]}.json"
            data = _json_bytes(plan)
            if out.exists() and out.read_bytes() != data:
                raise KitError(f"{out} 已存在且内容不同，不覆盖；换一个 --out")
            if not out.exists():
                atomic_write(out, data)
            print(f"计划已生成：{out}\n计划摘要：{digest}\n下一步：python scripts/plan.py validate {out}")
        elif args.cmd == "validate":
            plan = kitlib.read_object(args.plan)
            digest = plan_digest(plan)
            _require_wellformed(plan, pack)
            state = load_state(state_path_for(args.plan), digest)
            done = verified_done(plan, state, lib, pack)
            done |= set(reconcile(plan, done, lib, pack))
            errs, report = validate_plan(plan, pack, lib, done)
            print("\n".join(report))
            if errs:
                print("\n不能执行：\n" + "\n".join(f"- {e}" for e in errs), file=sys.stderr)
                return 1
            print(f"\n计划摘要：{digest}\n批准后执行：python scripts/plan.py apply {args.plan} --approved-digest {digest}")
        elif args.cmd == "trash":
            entries = trash_entries(lib)
            if not entries:
                print("回收区是空的")
            for e in entries:
                k = e["kind"]
                key = "ref" if k == "refs" else pack["kinds"].get(k, {}).get("ref_key", k)
                what = f"restore_{key} {e['name']}" if e["name"] else "（旧版本留下的备份，没有记录种类）"
                print(f"{e['entry']}\t{what}\t{', '.join(e['files'])}")
            if entries:
                print('\n恢复：请求里写 {"action": "restore_<种类>", "name": "<名字>", "from": "<条目名>"}，再走 create / validate / apply')
        else:
            for line in apply_plan(args.plan, args.approved_digest, pack, lib):
                print(line)
    except KitError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
