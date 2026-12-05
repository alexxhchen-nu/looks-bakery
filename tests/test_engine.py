"""引擎回归测试。运行：python -m unittest discover tests

测试用临时目录当个人库，不读取也不改动用户真实的库。
构建相关测试需要 PyYAML；没有 PyYAML 时这些测试会显示为 skipped，不会静默通过。
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kitlib  # noqa: E402
import validate  # noqa: E402

try:
    import build  # noqa: E402
    HAVE_YAML = True
except SystemExit:
    HAVE_YAML = False


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.lib = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.pack = kitlib.load_pack()

    def write_ref(self, ref_id, data):
        d = self.lib / "refs" / ref_id
        d.mkdir(parents=True, exist_ok=True)
        (d / "ref.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def base_ref(self):
        return dict(self.pack["refs"]["example-poster"])


class TestGolden(Base):
    def test_shipped_examples_match_golden(self):
        self.assertEqual(validate.main(["--library", str(self.lib), "--golden"]), 0)

    def test_changed_golden_is_detected(self):
        self.write_ref("mine", self.base_ref())
        text = kitlib.render("mine", library=self.lib)
        g = self.lib / "golden"
        g.mkdir()
        (g / "mine.txt").write_text(text + "多出来的一句", encoding="utf-8")
        self.assertEqual(validate.main(["--library", str(self.lib), "--golden"]), 1)


class TestRender(Base):
    def test_palette_override_replaces_all_colors(self):
        out = kitlib.render("example-poster", overrides={"palette": "teal-pink"}, library=self.lib)
        self.assertIn("#6CD3BF", out)
        self.assertNotIn("#7FA6D9", out)
        self.assertNotIn("#F2B38F", out)

    def test_glow_block_follows_switch(self):
        ref = self.base_ref()
        self.write_ref("off", ref)
        ref["glow"] = True
        self.write_ref("on", ref)
        # 防线里也有“光晕”二字，所以只认光晕块自己的句子
        self.assertNotIn("文字后面有一团柔和的", kitlib.render("off", library=self.lib))
        self.assertIn("文字后面有一团柔和的", kitlib.render("on", library=self.lib))

    def test_library_style_overrides_pack_style(self):
        (self.lib / "styles").mkdir()
        style = dict(self.pack["parts"]["styles"]["pastel-gradient"], texture="喷砂质感")
        (self.lib / "styles" / "pastel-gradient.json").write_text(json.dumps(style, ensure_ascii=False), encoding="utf-8")
        self.assertIn("喷砂质感", kitlib.render("example-poster", library=self.lib))

    def test_non_statue_subject_gets_no_statue_guard(self):
        out = kitlib.render("example-poster", library=self.lib)
        self.assertNotIn("石像", out)


class TestRefChecks(Base):
    def render_err(self, ref):
        self.write_ref("bad", ref)
        with self.assertRaises(kitlib.KitError) as cm:
            kitlib.render("bad", library=self.lib)
        return str(cm.exception)

    def test_missing_slot_names_fragment_and_slot(self):
        ref = self.base_ref()
        del ref["material"]
        self.assertIn("tone:material", self.render_err(ref))

    def test_unknown_field_is_reported(self):
        ref = self.base_ref()
        ref["subjct_share"] = "50%"
        self.assertIn("subjct_share", self.render_err(ref))

    def test_number_instead_of_string_is_reported(self):
        ref = self.base_ref()
        ref["ratio"] = 62.0
        self.assertIn("ratio 必须是字符串", self.render_err(ref))

    def test_string_false_switch_is_reported(self):
        ref = self.base_ref()
        ref["glow"] = "false"
        self.assertIn("glow 必须是 true 或 false", self.render_err(ref))

    def test_path_traversal_is_rejected(self):
        with self.assertRaises(kitlib.KitError):
            kitlib.render("../secret", library=self.lib)


class TestPackChecks(Base):
    def test_unknown_block_in_covers(self):
        t = {"fragments": [{"id": "a", "covers": ["nope"], "text": "x"}]}
        errs = kitlib.validate_fragments("类型", "t", t, self.pack["blocks"]["blocks"])
        self.assertTrue(any("nope" in e for e in errs))

    def test_duplicate_fragment_id(self):
        f = {"id": "a", "covers": ["medium"], "text": "x"}
        errs = kitlib.validate_fragments("类型", "t", {"fragments": [f, dict(f)]}, self.pack["blocks"]["blocks"])
        self.assertTrue(any("id 重复" in e for e in errs))

    def test_bad_hex_in_library_palette(self):
        (self.lib / "palettes").mkdir()
        (self.lib / "palettes" / "p.json").write_text(
            json.dumps({"top": {"name": "x", "hex": "6CD3BF"}}), encoding="utf-8")
        errs = kitlib.validate_library(self.pack, self.lib)
        self.assertTrue(any("不是 #RRGGBB" in e for e in errs))

    def test_declared_image_must_exist(self):
        ref = self.base_ref()
        ref["image"] = "image.png"
        self.write_ref("noimg", ref)
        errs = kitlib.validate_library(self.pack, self.lib)
        self.assertTrue(any("image.png" in e for e in errs))


@unittest.skipUnless(HAVE_YAML, "需要 PyYAML 才能测试构建")
class TestBuild(Base):
    def setUp(self):
        super().setUp()
        self.src = self.lib / "src"
        shutil.copytree(kitlib.PACK_SRC, self.src)
        self.dist = self.lib / "dist" / "pack.json"

    def build(self, **kw):
        return build.build(src=self.src, dist=self.dist, **kw)

    def edit_example(self, old, new):
        p = self.src / "examples" / "example-poster.yml"
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def test_dist_matches_source(self):
        self.assertIn("一致", build.build(check=True))

    def test_unquoted_ratio_is_caught(self):
        self.edit_example('ratio: "1:2.00"', "ratio: 1:2.00")
        with self.assertRaises(kitlib.KitError) as cm:
            self.build()
        self.assertIn("ratio 必须是字符串", str(cm.exception))

    def test_duplicate_key_is_caught(self):
        self.edit_example("glow: false", "glow: false\nglow: true")
        with self.assertRaises(kitlib.KitError) as cm:
            self.build()
        self.assertIn("重复的键", str(cm.exception))

    def test_stale_dist_is_caught(self):
        self.build()
        self.edit_example("keep it simple", "keep it simpler")
        with self.assertRaises(kitlib.KitError) as cm:
            self.build(check=True)
        self.assertIn("已过期", str(cm.exception))

    def test_name_must_match_filename(self):
        p = self.src / "styles" / "pastel-gradient.yml"
        p.write_text(p.read_text(encoding="utf-8").replace("name: pastel-gradient", "name: other"), encoding="utf-8")
        with self.assertRaises(kitlib.KitError):
            self.build()


class TestGoldenUpdate(Base):
    def test_update_writes_only_the_named_ref_and_never_overwrites_silently(self):
        self.write_ref("a", self.base_ref())
        self.write_ref("b", dict(self.base_ref(), headline="second"))
        lib = str(self.lib)
        self.assertEqual(validate.main(["--library", lib, "--update-golden", "a"]), 0)
        self.assertTrue((self.lib / "golden" / "a.txt").exists())
        self.assertFalse((self.lib / "golden" / "b.txt").exists())
        before = (self.lib / "golden" / "a.txt").read_text(encoding="utf-8")
        self.write_ref("a", dict(self.base_ref(), headline="changed"))
        self.assertEqual(validate.main(["--library", lib, "--update-golden", "a"]), 1)
        self.assertEqual((self.lib / "golden" / "a.txt").read_text(encoding="utf-8"), before)
        self.assertEqual(validate.main(["--library", lib, "--update-golden", "a", "--overwrite"]), 0)
        self.assertIn("changed", (self.lib / "golden" / "a.txt").read_text(encoding="utf-8"))

    def test_unknown_ref_is_reported(self):
        self.assertEqual(validate.main(["--library", str(self.lib), "--update-golden", "nope"]), 1)


class TestPaths(unittest.TestCase):
    def paths(self, **env):
        keys = ("LOOKS_BAKERY_HOME", "LOOKS_BAKERY_LIBRARY", "LOOKS_BAKERY_PROJECTS")
        clean = {k: v for k, v in os.environ.items() if k not in keys}
        with mock.patch.dict(os.environ, {**clean, **env}, clear=True):
            return kitlib.home_root(), kitlib.library_root(), kitlib.projects_root()

    def test_default_layout_splits_library_and_projects(self):
        home, lib, proj = self.paths()
        self.assertEqual(home, Path.home() / "looks-bakery")
        self.assertEqual(lib, home / "library")
        self.assertEqual(proj, home / "projects")

    def test_home_moves_both(self):
        home, lib, proj = self.paths(LOOKS_BAKERY_HOME="/data/lb")
        self.assertEqual((lib, proj), (Path("/data/lb/library"), Path("/data/lb/projects")))

    def test_specific_variables_override_home(self):
        _, lib, proj = self.paths(LOOKS_BAKERY_HOME="/data/lb", LOOKS_BAKERY_LIBRARY="/x/lib",
                                  LOOKS_BAKERY_PROJECTS="/x/proj")
        self.assertEqual((lib, proj), (Path("/x/lib"), Path("/x/proj")))


if __name__ == "__main__":
    unittest.main()
