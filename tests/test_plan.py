"""受控写入（plan.py）的端到端测试。运行：python -m unittest discover tests

每个测试用临时目录当个人库，检查的是磁盘上的真实文件，不只是函数返回值。
"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kitlib  # noqa: E402
import plan as planlib  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image-bytes"


class PlanBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.lib = root / "lib"
        self.lib.mkdir()
        self.work = root / "work"
        self.work.mkdir()
        self.img = self.work / "pic.png"
        self.img.write_bytes(PNG)
        self.pack = kitlib.load_pack()
        self._n = 0

    def ref_data(self, **kw):
        d = dict(self.pack["refs"]["example-poster"])
        d.update(kw)
        return d

    def make_plan(self, ops, lib=None):
        lib = lib or self.lib
        plan = planlib.create_plan({"operations": ops}, lib, self.pack)
        self._n += 1
        path = self.work / f"plan-{self._n}.json"
        path.write_bytes(planlib._json_bytes(plan))
        return path, planlib.plan_digest(plan)

    def apply(self, path, digest):
        return planlib.apply_plan(path, digest, self.pack, self.lib)

    def snapshot(self):
        return {str(p.relative_to(self.lib)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(self.lib.rglob("*")) if p.is_file()}


class TestHappyPath(PlanBase):
    def test_add_ref_with_image_end_to_end(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "mine", "data": self.ref_data(),
                                        "image": str(self.img)}])
        out = self.apply(path, digest)
        self.assertIn("完成", out[0])
        d = self.lib / "refs" / "mine"
        self.assertEqual((d / "image.png").read_bytes(), PNG)
        self.assertEqual(json.loads((d / "ref.json").read_text(encoding="utf-8"))["image"], "image.png")
        self.assertEqual(kitlib.validate_library(self.pack, self.lib), [])
        self.assertIn("keep it simple", kitlib.render("mine", library=self.lib))
        state = json.loads(planlib.state_path_for(path).read_text(encoding="utf-8"))
        self.assertEqual(state["ops"]["op-1"]["status"], "done")

    def test_palette_and_ref_using_it_in_one_plan(self):
        pal = dict(self.pack["parts"]["palettes"]["blue-peach"], name="mine-pal")
        path, digest = self.make_plan([
            {"action": "add_palette", "name": "mine-pal", "data": pal},
            {"action": "add_ref", "name": "r", "data": self.ref_data(palette="mine-pal")}])
        self.apply(path, digest)
        self.assertEqual(kitlib.validate_library(self.pack, self.lib), [])

    def test_replace_backs_up_old_and_carries_image(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(),
                                  "image": str(self.img)}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "replace_ref", "name": "x",
                                  "data": self.ref_data(headline="changed", image="image.png")}])
        self.apply(p2, d2)
        self.assertIn("changed", kitlib.render("x", library=self.lib))
        self.assertEqual((self.lib / "refs" / "x" / "image.png").read_bytes(), PNG)
        olds = list((self.lib / ".trash").rglob("ref.json"))
        self.assertEqual(len(olds), 1)
        self.assertIn("keep it simple", olds[0].read_text(encoding="utf-8"))

    def test_delete_moves_to_trash(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        self.apply(p2, d2)
        self.assertFalse((self.lib / "refs" / "x").exists())
        self.assertEqual(len(list((self.lib / ".trash").rglob("ref.json"))), 1)

    def test_cli_create_validate_apply(self):
        req = self.work / "request.json"
        req.write_text(json.dumps({"operations": [{"action": "add_ref", "name": "cli", "data": self.ref_data()}]}),
                       encoding="utf-8")
        plan_out = self.work / "cli-plan.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(planlib.main(["create", str(req), "--library", str(self.lib), "--out", str(plan_out)]), 0)
            self.assertEqual(planlib.main(["validate", str(plan_out), "--library", str(self.lib)]), 0)
        digest = planlib.plan_digest(json.loads(plan_out.read_text(encoding="utf-8")))
        self.assertIn(digest, buf.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(planlib.main(["apply", str(plan_out), "--approved-digest", digest,
                                           "--library", str(self.lib)]), 0)
        self.assertTrue((self.lib / "refs" / "cli" / "ref.json").is_file())


class TestGateRefusesWithoutWriting(PlanBase):
    def assert_refused(self, fn, *needles):
        before = self.snapshot()
        with self.assertRaises(kitlib.KitError) as cm:
            fn()
        for n in needles:
            self.assertIn(n, str(cm.exception))
        self.assertEqual(self.snapshot(), before, "被拒绝的操作不能留下任何文件")

    def test_wrong_digest(self):
        path, _ = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.assert_refused(lambda: self.apply(path, "0" * 64), "不一致")

    def test_plan_edited_after_approval(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["operations"][0]["data"]["headline"] = "sneaky"
        path.write_bytes(planlib._json_bytes(plan))
        self.assert_refused(lambda: self.apply(path, digest), "不一致")

    def test_invalid_data_is_rejected_before_any_write(self):
        bad = self.ref_data(ratio=2.0)  # 数字，不是字符串
        good = self.ref_data()
        path, digest = self.make_plan([
            {"action": "add_ref", "name": "good", "data": good},
            {"action": "add_ref", "name": "bad", "data": bad}])
        self.assert_refused(lambda: self.apply(path, digest), "ratio 必须是字符串")
        self.assertFalse((self.lib / "refs" / "good").exists(), "有效操作也不能先写入")

    def test_unknown_field_typo(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(subjct_share="1")}])
        self.assert_refused(lambda: self.apply(path, digest), "subjct_share")

    def test_stale_precondition(self):
        stale, stale_digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        other, other_digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(headline="other")}])
        self.apply(other, other_digest)
        self.assert_refused(lambda: self.apply(stale, stale_digest), "当前状态和计划生成时不同")

    def test_two_ops_on_same_target(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()},
                                       {"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.assert_refused(lambda: self.apply(path, digest), "多个操作针对")

    def test_deleting_palette_that_a_ref_uses(self):
        pal = dict(self.pack["parts"]["palettes"]["blue-peach"], name="p1")
        p1, d1 = self.make_plan([{"action": "add_palette", "name": "p1", "data": pal},
                                 {"action": "add_ref", "name": "r", "data": self.ref_data(palette="p1")}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_palette", "name": "p1"}])
        self.assert_refused(lambda: self.apply(p2, d2), "无法渲染")
        self.assertTrue((self.lib / "palettes" / "p1.json").is_file())

    def test_image_changed_after_plan(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(),
                                        "image": str(self.img)}])
        self.img.write_bytes(PNG + b"changed")
        self.assert_refused(lambda: self.apply(path, digest), "被改动")

    def test_plan_for_another_library(self):
        other = Path(self._tmp.name) / "other"
        other.mkdir()
        path, digest = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}], lib=other)
        self.assert_refused(lambda: self.apply(path, digest), "当前库是")

    def test_bad_requests_fail_at_create(self):
        for ops, needle in [
            ([{"action": "rename_ref", "name": "x"}], "action"),
            ([{"action": "add_ref", "name": "../evil", "data": {}}], "不合法"),
            ([{"action": "delete_ref", "name": "x", "data": {}}], "删除操作"),
            ([{"action": "add_ref", "name": "x", "data": {}, "image": str(self.work / "no.png")}], "不存在"),
            ([{"action": "add_ref", "name": "x", "data": {}, "image": str(self.work / "a.txt")}], "不存在"),
        ]:
            with self.assertRaises(kitlib.KitError) as cm:
                planlib.create_plan({"operations": ops}, self.lib, self.pack)
            self.assertIn(needle, str(cm.exception))

    def test_validate_never_writes(self):
        path, _ = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(), "image": str(self.img)}])
        before = self.snapshot()
        plan = json.loads(path.read_text(encoding="utf-8"))
        errs, report = planlib.validate_plan(plan, self.pack, self.lib)
        self.assertEqual(errs, [])
        self.assertTrue(report)
        self.assertEqual(self.snapshot(), before)


class TestResume(PlanBase):
    def test_failed_op_resumes_without_repeating_done_ops(self):
        path, digest = self.make_plan([
            {"action": "add_ref", "name": "a", "data": self.ref_data()},
            {"action": "add_ref", "name": "b", "data": self.ref_data(headline="second")}])
        orig = planlib._execute_op
        calls = []
        failed_once = []

        def flaky(op, library, d, pack):
            calls.append(op["id"])
            if op["id"] == "op-2" and not failed_once:
                failed_once.append(1)
                raise OSError("磁盘错误")
            return orig(op, library, d, pack)

        with mock.patch.object(planlib, "_execute_op", flaky):
            with self.assertRaises(kitlib.KitError) as cm:
                self.apply(path, digest)
            self.assertIn("重新运行 apply", str(cm.exception))
            state = json.loads(planlib.state_path_for(path).read_text(encoding="utf-8"))
            self.assertEqual(state["ops"]["op-1"]["status"], "done")
            self.assertEqual(state["ops"]["op-2"]["status"], "failed")
            self.assertTrue((self.lib / "refs" / "a" / "ref.json").is_file())
            self.assertFalse((self.lib / "refs" / "b").exists())
            self.apply(path, digest)
        self.assertEqual(calls, ["op-1", "op-2", "op-2"], "op-1 不能被重复执行")
        self.assertTrue((self.lib / "refs" / "b" / "ref.json").is_file())
        self.assertEqual(kitlib.validate_library(self.pack, self.lib), [])

    def test_rerunning_a_finished_plan_is_a_noop(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "a", "data": self.ref_data()}])
        self.apply(path, digest)
        before = self.snapshot()
        out = self.apply(path, digest)
        self.assertIn("跳过", out[0])
        self.assertEqual(self.snapshot(), before)

    def test_tampered_result_blocks_resume(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "a", "data": self.ref_data()}])
        self.apply(path, digest)
        (self.lib / "refs" / "a" / "ref.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(kitlib.KitError) as cm:
            self.apply(path, digest)
        self.assertIn("不一致", str(cm.exception))

    def test_crash_after_write_before_state_is_recovered(self):
        path, digest = self.make_plan([{"action": "add_ref", "name": "a", "data": self.ref_data()}])
        self.apply(path, digest)
        planlib.state_path_for(path).unlink()  # 模拟：已写入库，但状态文件没来得及写
        out = self.apply(path, digest)
        self.assertIn("补记", out[0])
        self.assertEqual(self.apply(path, digest)[0].split("：")[1][:4], "此前已完")

    def test_crash_after_delete_before_state_is_recovered(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        self.apply(p2, d2)
        planlib.state_path_for(p2).unlink()
        self.assertIn("补记", self.apply(p2, d2)[0])

    def test_deleted_by_someone_else_is_not_mistaken_for_done(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        import shutil
        shutil.rmtree(self.lib / "refs" / "x")  # 手工删除，没有 .trash 备份
        with self.assertRaises(kitlib.KitError):
            self.apply(p2, d2)


class TestRestore(PlanBase):
    def trash_entry_for(self, name):
        found = [e for e in planlib.trash_entries(self.lib) if e["name"] == name]
        self.assertTrue(found, planlib.trash_entries(self.lib))
        return found[-1]["entry"]

    def test_restore_deleted_ref_with_image(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(), "image": str(self.img)}])
        self.apply(p1, d1)
        original = (self.lib / "refs" / "x" / "ref.json").read_bytes()
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        self.apply(p2, d2)
        entry = self.trash_entry_for("x")
        p3, d3 = self.make_plan([{"action": "restore_ref", "name": "x", "from": entry}])
        self.apply(p3, d3)
        self.assertEqual((self.lib / "refs" / "x" / "ref.json").read_bytes(), original)
        self.assertEqual((self.lib / "refs" / "x" / "image.png").read_bytes(), PNG)
        self.assertTrue((self.lib / ".trash" / entry / "x" / "ref.json").is_file(), "备份必须保留")

    def test_restore_over_existing_backs_up_current(self):
        p1, d1 = self.make_plan([{"action": "add_palette", "name": "p", "data": dict(self.pack["parts"]["palettes"][
            next(iter(self.pack["parts"]["palettes"]))])}])
        self.apply(p1, d1)
        old = (self.lib / "palettes" / "p.json").read_bytes()
        changed = json.loads(old)
        changed["bottom"]["hex"] = "#7B4B34"
        p2, d2 = self.make_plan([{"action": "replace_palette", "name": "p", "data": changed}])
        self.apply(p2, d2)
        entry = self.trash_entry_for("p")
        p3, d3 = self.make_plan([{"action": "restore_palette", "name": "p", "from": entry}])
        self.apply(p3, d3)
        self.assertEqual((self.lib / "palettes" / "p.json").read_bytes(), old)
        self.assertEqual(sum(1 for e in planlib.trash_entries(self.lib) if e["name"] == "p"), 2)

    def test_restore_rejects_bad_sources(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data()}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        self.apply(p2, d2)
        entry = self.trash_entry_for("x")
        for bad in ("../x", "nope", ".meta.json", "", None):
            with self.assertRaises(kitlib.KitError, msg=repr(bad)):
                planlib.create_plan({"operations": [{"action": "restore_ref", "name": "x", "from": bad}]},
                                    self.lib, self.pack)
        with self.assertRaises(kitlib.KitError):  # 名字和备份不符
            planlib.create_plan({"operations": [{"action": "restore_ref", "name": "y", "from": entry}]},
                                self.lib, self.pack)
        with self.assertRaises(kitlib.KitError):  # 恢复不能带 data
            planlib.create_plan({"operations": [{"action": "restore_ref", "name": "x", "from": entry,
                                                 "data": {}}]}, self.lib, self.pack)
        with self.assertRaises(kitlib.KitError):  # 只有恢复能带 from
            planlib.create_plan({"operations": [{"action": "delete_ref", "name": "x", "from": entry}]},
                                self.lib, self.pack)

    def test_tampered_backup_after_approval_is_refused(self):
        p1, d1 = self.make_plan([{"action": "add_ref", "name": "x", "data": self.ref_data(), "image": str(self.img)}])
        self.apply(p1, d1)
        p2, d2 = self.make_plan([{"action": "delete_ref", "name": "x"}])
        self.apply(p2, d2)
        entry = self.trash_entry_for("x")
        p3, d3 = self.make_plan([{"action": "restore_ref", "name": "x", "from": entry}])
        (self.lib / ".trash" / entry / "x" / "image.png").write_bytes(b"swapped")
        before = self.snapshot()
        with self.assertRaises(kitlib.KitError):
            self.apply(p3, d3)
        self.assertEqual(self.snapshot(), before)


class TestHostileInput(PlanBase):
    def test_hand_edited_op_id_cannot_escape_library(self):
        victim = Path(self._tmp.name) / "victim"
        victim.mkdir()
        (victim / "precious.txt").write_text("keep", encoding="utf-8")
        path, _ = self.make_plan([{"action": "add_ref", "name": "a", "data": self.ref_data()}])
        plan = json.loads(path.read_text(encoding="utf-8"))
        plan["operations"][0]["id"] = "../../../victim"
        path.write_bytes(planlib._json_bytes(plan))
        digest = planlib.plan_digest(plan)
        before = self.snapshot()
        with self.assertRaises(kitlib.KitError):
            self.apply(path, digest)
        self.assertTrue((victim / "precious.txt").exists())
        self.assertEqual(self.snapshot(), before)

    def test_id_regex_rejects_newline_dot_and_reserved_names(self):
        for bad in ("abc\n", "a.", "CON", "con.txt", "../x", ""):
            with self.assertRaises(kitlib.KitError, msg=repr(bad)):
                kitlib._check_id(bad, "测试")
        self.assertEqual(kitlib._check_id("good-name_1.v2", "测试"), "good-name_1.v2")

    def test_corrupt_recipe_gives_kit_error_not_traceback(self):
        (self.lib / "types").mkdir()
        (self.lib / "types" / "bad.json").write_text('{"fragments": "oops"}', encoding="utf-8")
        ref = self.ref_data(type="bad")
        (self.lib / "refs" / "r").mkdir(parents=True)
        (self.lib / "refs" / "r" / "ref.json").write_text(json.dumps(ref), encoding="utf-8")
        with self.assertRaises(kitlib.KitError):
            kitlib.render("r", library=self.lib)

    def test_legacy_library_hint(self):
        home = Path(self._tmp.name) / "home"
        (home / "looks-bakery-library").mkdir(parents=True)
        env = {k: v for k, v in __import__("os").environ.items()
               if k not in ("LOOKS_BAKERY_LIBRARY", "LOOKS_BAKERY_HOME")}
        with mock.patch.dict("os.environ", env, clear=True), mock.patch.object(Path, "home", return_value=home):
            self.assertIn("looks-bakery-library", kitlib.legacy_hint(home / "looks-bakery" / "library"))
            (home / "looks-bakery" / "library").mkdir(parents=True)
            self.assertIsNone(kitlib.legacy_hint(home / "looks-bakery" / "library"))
        with mock.patch.dict("os.environ", {"LOOKS_BAKERY_LIBRARY": "x"}):
            self.assertIsNone(kitlib.legacy_hint(home / "nope"))


if __name__ == "__main__":
    unittest.main()
