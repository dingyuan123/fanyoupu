"""Validate native uni-app x route registrations and source linkage."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "client"
CFG = json.loads((ROOT / "pages.json").read_text(encoding="utf-8"))
MAIN = {p["path"] for p in CFG["pages"]}
SUB = {f"{pkg['root']}/{p['path']}" for pkg in CFG["subPackages"] for p in pkg["pages"]}
ROUTES = MAIN | SUB
STATE = (ROOT / "services/app-state.uts").read_text(encoding="utf-8")


class RouteTests(unittest.TestCase):
    def test_native_tabs(self):
        self.assertEqual(len(MAIN), 5)
        self.assertEqual(len(CFG["tabBar"]["list"]), 5)
        self.assertEqual({p["pagePath"] for p in CFG["tabBar"]["list"]}, MAIN)
        self.assertFalse(CFG["tabBar"].get("custom", False))
        self.assertEqual(CFG["globalStyle"]["navigationStyle"], "default")
        for p in CFG["tabBar"]["list"]:
            for key in ("iconPath", "selectedIconPath"):
                path = ROOT / p[key]
                self.assertTrue(path.is_file(), path)
                self.assertLessEqual(path.stat().st_size, 40 * 1024)

    def test_subpackages_have_individual_pages(self):
        self.assertEqual(len(CFG["subPackages"]), 3)
        self.assertEqual(len(SUB), 13)
        self.assertIn("packages/recipes/album/index", SUB)
        self.assertIn("packages/recipes/reunion/index", SUB)
        self.assertTrue({"packages/recipes/mine/index", "packages/recipes/write/index", "packages/recipes/shared/index"} <= SUB)
        self.assertFalse(MAIN & SUB)
        actual = {p.relative_to(ROOT).as_posix()[:-5] for folder in ("pages", "packages") for p in (ROOT / folder).rglob("*.uvue")}
        self.assertEqual(actual, ROUTES)
        self.assertEqual(CFG["pages"][0]["path"], "pages/index/index")

    def test_fixed_actions_outside_scroll(self):
        for route, label in [
            ("kitchen/pantry", "添加食材"),
            ("recipes/mine", "记一道拿手菜"),
            ("recipes/write", "保存并预览"),
        ]:
            page = (ROOT / "packages" / route / "index.uvue").read_text(encoding="utf-8")
            content, footer = page.split("</scroll-view>")
            self.assertIn('class="action-scroll"', content)
            self.assertNotIn(label, content)
            self.assertIn('class="action-footer"', footer)
            self.assertIn(':compact="true"', footer)
            self.assertIn(label, footer)
        mine = (ROOT / "packages/recipes/mine/index.uvue").read_text(encoding="utf-8")
        self.assertNotIn("<textarea", mine)
        self.assertIn("push('/packages/recipes/write/index')", mine)

    def test_home_only_dishes_scroll(self):
        page = (ROOT / "pages/index/index.uvue").read_text(encoding="utf-8").split("<script")[0]
        self.assertTrue(CFG["pages"][0]["style"]["disableScroll"])
        top, rest = page.split("<scroll-view")
        dishes, bottom = rest.split("</scroll-view>")
        for label in ["家庭偏好", "我的冰箱", "菜谱搜索", "年夜饭", "menuSummary"]:
            self.assertIn(label, top)
        for label in ['v-for="r in menu"', "toggleLock(", "openRecipe(", "swapDish("]:
            self.assertIn(label, dishes)
        for label in ["menuCost", "换一套", "就吃这个", "查看饭计划", "返回推荐", "重新搭配"]:
            self.assertIn(label, bottom)

    def test_no_simulated_page_navigation(self):
        for route in ROUTES:
            page = (ROOT / (route + ".uvue")).read_text(encoding="utf-8")
            self.assertNotRegex(page, r"page\s*==|page\s*!=|class=\"nav\"|class=\"back\"|pageTitle\(")
            self.assertIn("<template>", page)
            self.assertIn("onShow(" if route in MAIN else "onLoad(", page)
            for rel in re.findall(r"from ['\"]([.][^'\"]+)['\"]", page):
                self.assertTrue(((ROOT / (route+".uvue")).parent / rel).is_file(), (route, rel))
        self.assertIn("uni.navigateTo({url:", STATE)
        self.assertIn("uni.switchTab({url:", STATE)
        self.assertIn("uni.navigateBack({delta:1", STATE)
        self.assertNotRegex(STATE, r"\bpage\.value|\btab\.value|\bgo\(")
        for dest in re.findall(r"['\"](/(?:pages|packages)/[^?'\" ]+)", STATE):
            self.assertIn(dest[1:], ROUTES)
        for dest in re.findall(r"push\('(/[^?']+)", STATE):
            self.assertIn(dest[1:], SUB)

    def test_route_params_and_timer_lifecycle(self):
        for route, params in {
            "packages/recipes/detail/index": ["id"],
            "packages/cooking/cook/index": ["id"],
            "packages/kitchen/food/index": ["id","kind","planId"],
            "packages/kitchen/allocation/index": ["id","planId"],
        }.items():
            page = (ROOT / (route + ".uvue")).read_text(encoding="utf-8")
            for param in params:
                self.assertIn("options['" + param + "']", page)
        cook = (ROOT / "packages/cooking/cook/index.uvue").read_text(encoding="utf-8")
        self.assertIn("onHide(", cook)
        self.assertIn("onUnload(", cook)
        self.assertIn("clearInterval(", cook)


if __name__ == "__main__":
    unittest.main(verbosity=2)
