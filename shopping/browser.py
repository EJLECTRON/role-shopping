"""Optional end-to-end test. Run with manage.py test shopping.browser."""
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from playwright.sync_api import sync_playwright


class ShoppingFlow(StaticLiveServerTestCase):
    def check_spacing(self, page):
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertEqual(page.locator("button:visible").evaluate_all("""buttons => buttons.filter(b => {
            const bounds = b.getBoundingClientRect();
            return bounds.left < 12 || bounds.right > innerWidth - 12 || b.scrollWidth > b.clientWidth + 1;
        }).map(b => b.outerHTML)"""), [])

    def signup(self, browser, name, width):
        page = browser.new_page(viewport={"width": width, "height": 812}, has_touch=width < 760)
        page.set_default_timeout(4000)
        page.goto(self.live_server_url, wait_until="networkidle")
        page.get_by_text("Create an account").click()
        if width < 760:
            page.get_by_text("Create account", exact=True).click()
            page.locator(".errorlist li").first.wait_for()
            self.assertEqual(page.locator(".errorlist li").count(), 3)
            self.assertEqual(page.locator(".errorlist").first.evaluate(
                "el => getComputedStyle(el).listStyleType"
            ), "disc")
            self.check_spacing(page)
        page.get_by_label("Username").fill(name)
        for field in ("Password", "Confirm password"):
            page.get_by_label(field, exact=True).fill("a-test-password!597")
        page.get_by_text("Create account", exact=True).click()
        page.get_by_text("Shopping lists", exact=True).wait_for()
        self.check_spacing(page)
        return page

    def touch_drag(self, page, source, target):
        page.locator(".board").evaluate("el => el.scrollIntoView()")
        start = source.bounding_box()
        end = target.bounding_box()
        session = page.context.new_cdp_session(page)
        for event, box in [("touchStart", start), ("touchMove", end), ("touchEnd", None)]:
            points = [{"x": box["x"] + 20, "y": box["y"] + 20}] if box else []
            session.send("Input.dispatchTouchEvent", {"type": event, "touchPoints": points})
        session.detach()

    def test_in_place_updates(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                page = self.signup(browser, "jamie", 375)
                page.get_by_label("New list name").fill("Weekend")
                page.get_by_text("Create list").click()
                page.locator(".board").wait_for()
                page.wait_for_load_state("domcontentloaded")
                page.evaluate("window.originalDocument = true")
                add = page.get_by_label("Item", exact=True)
                for name in ("Coffee", "Bread"):
                    add.fill(name)
                    add.press("Enter")
                    page.get_by_role("checkbox", name=name).wait_for()
                add.fill("Still typing")
                page.locator(".sharing summary").click()
                page.locator(".settings summary").click()
                page.get_by_label("Edit Bread").click()
                page.get_by_label("Item name").fill("Draft")
                coffee = page.get_by_role("checkbox", name="Coffee")
                coffee.evaluate("el => el.scrollIntoView({block: 'center'})")
                offset = page.evaluate("scrollY")
                self.assertGreater(offset, 0)

                # All three taps happen before the first response is delivered.
                requests = []
                page.on("response", lambda r: requests.append(r) if r.request.method == "POST" else None)
                with page.expect_response(lambda r: r.request.method == "POST" and len(requests) == 3):
                    states = coffee.evaluate("""el => [1,2,3].map(() => {
                        el.click();
                        return el.getAttribute('aria-checked');
                    })""")
                self.assertEqual(states, ["true", "false", "true"])
                self.assertTrue(all(r.ok for r in requests))
                page.get_by_text("List master · 1 of 2 bought").wait_for()
                self.assertEqual(offset, page.evaluate("scrollY"))
                self.assertEqual(page.locator(".workspace > details[open]").count(), 2)
                self.assertEqual(add.input_value(), "Still typing")
                self.assertEqual(page.get_by_label("Item name").input_value(), "Draft")
                page.get_by_text("Cancel", exact=True).filter(visible=True).click()

                page.route(page.url, lambda route: route.abort(), times=1)
                coffee.click()
                page.locator(".save-error").wait_for()
                self.assertTrue(coffee.is_checked())
                page.get_by_label("Remove Bread").click()
                page.get_by_text("List master · 1 of 1 bought").wait_for()
                self.assertTrue(page.evaluate("window.originalDocument"))
                page.get_by_text("Collapse all", exact=True).tap()
                page.get_by_text("Expand all", exact=True).wait_for()
                self.assertEqual(page.locator(".basket[open]").count(), 0)
                self.assertFalse(coffee.is_visible())
                page.reload()
                page.get_by_text("Expand all", exact=True).tap()
                self.assertTrue(coffee.is_checked())
                self.assertEqual(page.get_by_role("checkbox").count(), 1)
                summary = page.locator('.basket[data-assignee=""] summary')
                summary.press("Space")
                self.assertFalse(coffee.is_visible())
                summary.press("Enter")
                self.assertTrue(coffee.is_visible())
            finally:
                browser.close()

    def test_shopping_flow(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                owner = self.signup(browser, "alex", 320)
                member = self.signup(browser, "chris", 1280)
                owner.get_by_label("New list name").fill("Market")
                owner.get_by_text("Create list").click()
                owner.locator(".board").wait_for()
                owner.wait_for_load_state("domcontentloaded")
                owner.evaluate("window.originalDocument = true")
                owner.get_by_label("Item", exact=True).fill("Whole milk")
                owner.get_by_text("Add item").click()
                owner.locator("summary").first.click()
                owner.get_by_label("Tote username").fill("chris")
                self.assertEqual(owner.locator("select").count(), 0)
                owner.get_by_role("button", name="Share").click()
                owner.get_by_text("Revoke").wait_for()
                self.check_spacing(owner)
                owner.get_by_text("Share list", exact=False).first.click()
                owner.get_by_label("Move Whole milk", exact=True).tap()
                owner.get_by_role("button", name="@alex (you)").tap()
                owner.locator('[data-assignee="alex"] .grip').wait_for()
                chris = owner.locator('[data-assignee="chris"]')
                chris.locator("summary").tap()
                self.touch_drag(owner, owner.locator(".grip"), chris)
                chris.locator(".count", has_text="1").wait_for()
                self.assertFalse(chris.locator(".grip").is_visible())
                chris.locator("summary").tap()
                chris.locator(".grip").wait_for()
                self.assertTrue(owner.evaluate("window.originalDocument"))
                member.reload()
                member.get_by_text("Market", exact=True).click()
                member.locator(".board").wait_for()
                member.wait_for_load_state("domcontentloaded")
                member.evaluate("window.originalDocument = true")
                member.locator('[data-assignee="chris"] .grip').drag_to(
                    member.locator('[data-assignee="alex"]')
                )
                member.locator('[data-assignee="alex"] .grip').wait_for()
                member.get_by_label("Edit Whole milk").click()
                member.get_by_label("Item name").fill("Oat milk")
                member.get_by_text("Save", exact=True).click()
                member.get_by_role("checkbox", name="Oat milk").click()
                member.get_by_text("List settings").click()
                member.get_by_label("List name").fill("Supermarket")
                member.get_by_text("Rename", exact=True).click()
                member.get_by_role("heading", name="Supermarket").wait_for()
                self.assertTrue(member.evaluate("window.originalDocument"))
                owner.reload()
                owner.get_by_role("heading", name="Supermarket").wait_for()
                owner.get_by_text("List master · 1 of 1 bought").wait_for()
                owner.locator(".sharing summary").click()
                owner.get_by_text("Revoke").click()
                owner.locator(".member").wait_for(state="detached")
                self.assertEqual(member.reload().status, 404)
                long_name = "W" * 120
                owner.get_by_label("Item", exact=True).fill(long_name)
                owner.get_by_text("Add item").click()
                owner.get_by_role("checkbox", name=long_name).wait_for()
                owner.locator(".settings summary").click()
                self.check_spacing(owner)
                owner.get_by_label("Move " + long_name, exact=True).press("Enter")
                owner.get_by_role("dialog").wait_for()
                self.check_spacing(owner)
                owner.keyboard.press("Escape")
                owner.get_by_text("Sign out").click()
                owner.get_by_text("Welcome back").wait_for()
            finally:
                browser.close()
