"""部件种类注册表的测试：新增一种部件、一个类型、一个动作都不需要改引擎。

运行：python -m unittest discover tests
需要 PyYAML 的测试在没有 PyYAML 时显示为 skipped。
"""
import contextlib
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import describe  # noqa: E402
import kitlib  # noqa: E402
import plan as planlib  # noqa: E402
import render as renderlib  # noqa: E402

try:
    import build  # noqa: E402
    HAVE_YAML = True
except SystemExit:
    HAVE_YAML = False

FONT_KIND = """  fonts:
    label: 字体
    ref_key: font
    role: values
    validator: named_items
    required: false
    order: 15
"""
MINI_TYPE = """name: mini
description: 注册表测试用的最小类型
fragments:
  - { id: a, covers: [medium], text: "{{subject}}。" }
  - { id: f, covers: [text], when: heading, text: "标题字体用{{heading.name}}。" }
"""
MINI_REF = """type: mini
style: pastel-gradient
palette: blue-peach
subject: 一只猫
"""


class TestShippedRegistry(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.lib = Path(self._tmp.name)
        self.pack = kitlib.load_pack()

    def test_cli_flags_come_from_the_registry(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(renderlib.main(["example-poster", "--palette", "teal-pink", "--library", str(self.lib)]), 0)
        self.assertIn("#6CD3BF", buf.getvalue())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            renderlib.main(["example-poster", "--font", "x", "--library", str(self.lib)])

    def test_unknown_override_key_is_rejected(self):
        with self.assertRaises(kitlib.KitError) as cm:
            kitlib.render("example-poster", overrides={"nope": "x"}, library=self.lib)
        self.assertIn("nope", str(cm.exception))

    def test_describe_runs_from_the_registry(self):
        lines = describe.describe(self.pack, "poster", {"styles": "pastel-gradient"}, self.lib)
        text = "\n".join(lines)
        self.assertIn("headline", text)
        self.assertTrue(all(k in text.split("固定字段：")[1] for k in ("type", "style", "palette")))

    def test_plan_can_add_a_style_and_a_ref_that_uses_it(self):
        style = dict(self.pack["parts"]["styles"]["pastel-gradient"], name="mine-style", texture="亚光砂面")
        ref = dict(self.pack["refs"]["example-poster"], style="mine-style")
        plan = planlib.create_plan({"operations": [
            {"action": "add_style", "name": "mine-style", "data": style},
            {"action": "add_ref", "name": "r", "data": ref}]}, self.lib, self.pack)
        errs, _ = planlib.validate_plan(plan, self.pack, self.lib)
        self.assertEqual(errs, [])
        path = self.lib / "plan.json"
        path.write_bytes(planlib._json_bytes(plan))
        planlib.apply_plan(path, planlib.plan_digest(plan), self.pack, self.lib)
        self.assertIn("亚光砂面", kitlib.render("r", library=self.lib))

    def test_plan_rejects_invalid_style_data(self):
        plan = planlib.create_plan({"operations": [
            {"action": "add_style", "name": "bad", "data": {"texture": 3}}]}, self.lib, self.pack)
        errs, _ = planlib.validate_plan(plan, self.pack, self.lib)
        self.assertTrue(any("texture 必须是字符串" in e for e in errs))

    def test_font_action_does_not_exist_until_registered(self):
        self.assertNotIn("add_font", planlib.action_table(self.pack))


class TestKindsValidation(unittest.TestCase):
    def kinds(self, **changes):
        base = {
            "types": {"label": "类型", "ref_key": "type", "role": "recipe", "validator": "fragments", "required": True},
            "styles": {"label": "风格", "ref_key": "style", "role": "values", "validator": "flat_strings",
                       "required": True, "order": 10},
        }
        for name, spec in changes.items():
            if spec is None:
                base.pop(name)
            else:
                base[name] = spec
        return base

    def assert_error(self, kinds, needle):
        errs = kitlib.validate_kinds(kinds)
        self.assertTrue(any(needle in e for e in errs), errs)

    def test_baseline_is_valid(self):
        self.assertEqual(kitlib.validate_kinds(self.kinds()), [])

    def test_exactly_one_recipe(self):
        two = {"types2": dict(self.kinds()["types"], ref_key="type2")}
        self.assert_error(self.kinds(**two), "恰好有一个")
        self.assert_error(self.kinds(types=None), "恰好有一个")

    def test_unknown_validator(self):
        self.assert_error(self.kinds(styles=dict(self.kinds()["styles"], validator="magic")), "validator")

    def test_duplicate_and_reserved_ref_keys(self):
        self.assert_error(self.kinds(extra=dict(self.kinds()["styles"], order=20)), "重复")
        self.assert_error(self.kinds(extra=dict(self.kinds()["styles"], ref_key="image", order=20)), "保留字段")

    def test_duplicate_order(self):
        self.assert_error(self.kinds(extra=dict(self.kinds()["styles"], ref_key="extra")), "order 10 与其他种类重复")

    def test_reserved_directory_name(self):
        self.assert_error(self.kinds(refs=dict(self.kinds()["styles"], ref_key="r", order=20)), "保留名")

    def test_ref_key_that_collides_with_cli_options(self):
        for rk in ("library", "list", "help"):
            self.assert_error(self.kinds(extra=dict(self.kinds()["styles"], ref_key=rk, order=20)), "保留字段")


@unittest.skipUnless(HAVE_YAML, "需要 PyYAML 才能测试构建")
class TestNewKindWithoutEngineChanges(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.src = self.root / "src"
        shutil.copytree(kitlib.PACK_SRC, self.src)

    def add_font_kind(self):
        kinds = self.src / "kinds.yml"
        kinds.write_text(kinds.read_text(encoding="utf-8").rstrip("\n") + "\n" + FONT_KIND, encoding="utf-8")
        (self.src / "fonts").mkdir()
        (self.src / "fonts" / "rounded.yml").write_text(
            "name: rounded\nheading: { name: Rounded Sans, license: OFL }\n", encoding="utf-8")
        (self.src / "types" / "mini.yml").write_text(MINI_TYPE, encoding="utf-8")
        (self.src / "examples" / "mini-plain.yml").write_text(MINI_REF, encoding="utf-8")
        (self.src / "examples" / "mini-font.yml").write_text(MINI_REF + "font: rounded\n", encoding="utf-8")

    def test_new_kind_builds_validates_and_renders(self):
        self.add_font_kind()
        pack = build.collect(self.src)
        self.assertEqual(kitlib.validate_pack(pack, self.root / "no-lib"), [])
        lib = self.root / "lib"
        with_font = kitlib.render_ref("mini-font", pack["refs"]["mini-font"], pack, lib)
        without = kitlib.render_ref("mini-plain", pack["refs"]["mini-plain"], pack, lib)
        self.assertEqual(with_font, "一只猫。标题字体用Rounded Sans。")
        self.assertEqual(without, "一只猫。", "required: false 的种类不指定时，依赖它的片段被跳过")

    def test_new_kind_gets_actions_and_overrides(self):
        self.add_font_kind()
        pack = build.collect(self.src)
        table = planlib.action_table(pack)
        self.assertEqual(table["add_font"], ("add", "fonts"))
        lib = self.root / "lib"
        out = kitlib.render_ref("mini-plain", pack["refs"]["mini-plain"], pack, lib, overrides={"font": "rounded"})
        self.assertIn("Rounded Sans", out)

    def test_invalid_font_file_is_rejected_by_its_validator(self):
        self.add_font_kind()
        (self.src / "fonts" / "rounded.yml").write_text("name: rounded\nheading: { license: OFL }\n", encoding="utf-8")
        with self.assertRaises(kitlib.KitError) as cm:
            build.build(src=self.src, dist=self.root / "dist" / "pack.json")
        self.assertIn("heading.name", str(cm.exception))

    def test_directory_without_a_registered_kind_is_rejected(self):
        (self.src / "fonts").mkdir()
        with self.assertRaises(kitlib.KitError) as cm:
            build.collect(self.src)
        self.assertIn("kinds.yml", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
