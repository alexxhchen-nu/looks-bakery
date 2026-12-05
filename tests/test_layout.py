"""版式数据：regions、slot_defaults、ratios。运行：python -m unittest discover tests"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kitlib  # noqa: E402


class LayoutBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.lib = Path(self._tmp.name)
        self.pack = kitlib.load_pack()

    def ref(self, **kw):
        r = copy.deepcopy(self.pack["refs"]["example-poster"])
        r.update(kw)
        return r

    def render(self, ref):
        return kitlib.render_ref("t", ref, self.pack, self.lib)


class TestDerivedDefaults(LayoutBase):
    def test_example_has_no_explicit_geometry_and_still_renders_the_same_numbers(self):
        ref = self.ref()
        for k in ("top_share", "text_height", "text_width", "subject_share"):
            self.assertNotIn(k, ref)
        out = self.render(ref)
        for needle in ("上方约 45%", "竖向约 50%", "宽度约占画面 62%", "占画面下方约 46%"):
            self.assertIn(needle, out)

    def test_region_override_changes_the_text(self):
        out = self.render(self.ref(regions={"subject": {"bbox": [520, 0, 1000, 1000]}}))
        self.assertIn("占画面下方约 48%", out)
        self.assertIn("上方约 45%", out)

    def test_explicit_old_field_still_wins(self):
        out = self.render(self.ref(subject_share="49%"))
        self.assertIn("占画面下方约 49%", out)


class TestRegionValidation(LayoutBase):
    def assert_refused(self, ref, needle):
        with self.assertRaises(kitlib.KitError) as cm:
            self.render(ref)
        self.assertIn(needle, str(cm.exception))

    def test_unknown_region(self):
        self.assert_refused(self.ref(regions={"footer": {"bbox": [0, 0, 10, 10]}}), "footer")

    def test_bad_bbox(self):
        for bad in ([0, 0, 10], [10, 0, 5, 10], [0, 0, 1001, 10], [0, 0, 10.5, 10], "x"):
            self.assert_refused(self.ref(regions={"subject": {"bbox": bad}}), "bbox")

    def test_override_may_only_set_bbox(self):
        self.assert_refused(self.ref(regions={"subject": {"bbox": [0, 0, 10, 10], "role": "text"}}), "只能写 bbox")

    def test_regions_on_a_type_without_regions_is_unknown_field(self):
        ref = copy.deepcopy(self.pack["refs"]["example-portrait"])
        ref["regions"] = {"x": {"bbox": [0, 0, 10, 10]}}
        with self.assertRaises(kitlib.KitError) as cm:
            kitlib.render_ref("t", ref, self.pack, self.lib)
        self.assertIn("未知字段", str(cm.exception))

    def test_type_regions_are_validated(self):
        t = copy.deepcopy(self.pack["parts"]["types"]["poster"])
        t["regions"]["calm"]["bbox"] = [500, 0, 100, 1000]
        errs = kitlib.validate_fragments("类型", "poster", t, self.pack["blocks"]["blocks"])
        self.assertTrue(any("bbox" in e for e in errs), errs)
        t = copy.deepcopy(self.pack["parts"]["types"]["poster"])
        del t["regions"]
        errs = kitlib.validate_fragments("类型", "poster", t, self.pack["blocks"]["blocks"])
        self.assertTrue(any("slot_defaults 需要 regions" in e for e in errs), errs)


class TestRatios(LayoutBase):
    def test_parse(self):
        self.assertAlmostEqual(kitlib.parse_ratio("9:16"), 0.5625)
        self.assertAlmostEqual(kitlib.parse_ratio("1:2.09"), 1 / 2.09)
        for bad in ("portrait", "9/16", "0:5", "", None, 3):
            self.assertIsNone(kitlib.parse_ratio(bad), repr(bad))

    def test_shipped_refs_and_library_style_ratios_pass(self):
        for r in ("1:2.00", "1:2.09", "1:2.20", "9:16"):
            self.render(self.ref(ratio=r))

    def test_wrong_ratio_is_refused(self):
        for r in ("16:9", "4:5", "1:1"):
            with self.assertRaises(kitlib.KitError, msg=r) as cm:
                self.render(self.ref(ratio=r))
            self.assertIn("不在这个版式支持的比例内", str(cm.exception))

    def test_ratio_must_be_a_ratio(self):
        with self.assertRaises(kitlib.KitError) as cm:
            self.render(self.ref(ratio="portrait"))
        self.assertIn("不是比例", str(cm.exception))

    def test_type_without_ratios_accepts_any(self):
        ref = copy.deepcopy(self.pack["refs"]["example-portrait"])
        ref["ratio"] = "16:9"
        kitlib.render_ref("t", ref, self.pack, self.lib)


class TestCenteredHero(LayoutBase):
    """第二个版式，而且不是海报：证明区域和比例机制不依赖海报。"""

    def hero(self, **kw):
        r = copy.deepcopy(self.pack["refs"]["example-hero"])
        r.update(kw)
        return r

    def test_renders_without_any_text_layout(self):
        out = kitlib.render_ref("t", self.hero(), self.pack, self.lib)
        self.assertIn("占画面约 70%", out)
        self.assertIn("四周各留出约 15%", out)
        self.assertNotIn("标题", out)

    def test_region_override(self):
        out = kitlib.render_ref("t", self.hero(regions={"hero": {"bbox": [100, 100, 900, 900]}}), self.pack, self.lib)
        self.assertIn("占画面约 80%", out)
        self.assertIn("四周各留出约 10%", out)

    def test_poster_ratio_is_not_accepted_here(self):
        with self.assertRaises(kitlib.KitError) as cm:
            kitlib.render_ref("t", self.hero(ratio="9:16"), self.pack, self.lib)
        self.assertIn("不在这个版式支持的比例内", str(cm.exception))

    def test_poster_regions_are_not_accepted_here(self):
        with self.assertRaises(kitlib.KitError) as cm:
            kitlib.render_ref("t", self.hero(regions={"calm": {"bbox": [0, 0, 10, 10]}}), self.pack, self.lib)
        self.assertIn("calm", str(cm.exception))


class TestPlaceWords(unittest.TestCase):
    def test_plain_language_positions(self):
        cases = {
            (0, 0, 1000, 500): "画面左侧", (0, 500, 1000, 1000): "画面右侧",
            (0, 0, 500, 1000): "画面上半部分", (500, 0, 1000, 1000): "画面下半部分",
            (0, 0, 500, 500): "画面左上角", (500, 500, 1000, 1000): "画面右下角",
            (250, 250, 750, 750): "画面中央", (0, 0, 1000, 1000): "整个画面",
            (300, 0, 700, 1000): "画面中间一带",
        }
        for bb, words in cases.items():
            self.assertEqual(kitlib.place_words(list(bb)), words, bb)


class TestSplitTwoPanel(LayoutBase):
    """第三个版式：分成两块。默认左右，用区域覆盖改成上下或 60/40。"""

    def split(self, **kw):
        r = copy.deepcopy(self.pack["refs"]["example-split"])
        r.update(kw)
        return kitlib.render_ref("t", r, self.pack, self.lib)

    def test_default_is_left_right_half_and_half(self):
        out = self.split()
        self.assertIn("画面左侧约占 50%，画面右侧约占 50%", out)
        self.assertIn("画面左侧：一只白色陶瓷马克杯", out)
        self.assertIn("画面右侧：同一只马克杯", out)

    def test_top_bottom_override(self):
        out = self.split(ratio="3:4", regions={"panel_a": {"bbox": [0, 0, 500, 1000]},
                                               "panel_b": {"bbox": [500, 0, 1000, 1000]}})
        self.assertIn("画面上半部分约占 50%，画面下半部分约占 50%", out)

    def test_sixty_forty_override(self):
        out = self.split(regions={"panel_a": {"bbox": [0, 0, 1000, 600]}, "panel_b": {"bbox": [0, 600, 1000, 1000]}})
        self.assertIn("约占 60%", out)
        self.assertIn("约占 40%", out)

    def test_divider_can_be_changed_or_removed_by_wording(self):
        self.assertIn("没有分隔线、两块直接相接", self.split(divider="没有分隔线、两块直接相接"))

    def test_unsupported_ratio_refused(self):
        with self.assertRaises(kitlib.KitError) as cm:
            self.split(ratio="21:9")
        self.assertIn("不在这个版式支持的比例内", str(cm.exception))


class TestCharacterSheet(LayoutBase):
    """第四个版式，也是第一个非商业的：同一个角色的多个固定角度。"""

    def sheet(self, **kw):
        r = copy.deepcopy(self.pack["refs"]["example-character"])
        r.update(kw)
        return kitlib.render_ref("t", r, self.pack, self.lib)

    def test_defaults_carry_the_consistency_rules(self):
        out = self.sheet()
        for needle in ("四个全身视角并排", "同一条地平线", "A 字站姿", "不要改动、美化或重新设计角色", "没有任何场景"):
            self.assertIn(needle, out)
        self.assertIn("约占画面宽度的 22%", out)

    def test_region_width_follows_the_override(self):
        out = self.sheet(regions={"front": {"bbox": [60, 30, 940, 330]}})
        self.assertIn("约占画面宽度的 30%", out)

    def test_wording_defaults_can_be_replaced(self):
        out = self.sheet(expression="表情自信，微笑")
        self.assertIn("表情自信，微笑", out)
        self.assertNotIn("眼睛看向观者", out)

    def test_square_ratio_refused(self):
        with self.assertRaises(kitlib.KitError):
            self.sheet(ratio="1:1")

    def test_no_text_or_scene_slots_are_required(self):
        r = copy.deepcopy(self.pack["refs"]["example-character"])
        for k in ("character", "wardrobe"):
            del r[k]
            with self.assertRaises(kitlib.KitError) as cm:
                kitlib.render_ref("t", r, self.pack, self.lib)
            self.assertIn("缺少槽位", str(cm.exception))
            r = copy.deepcopy(self.pack["refs"]["example-character"])


if __name__ == "__main__":
    unittest.main()
