"""The Appstore tile on Fire OS 8 must open Amazon's Appstore page and keep it open (issue #300).

On Fire OS 8.1.8.6 the Appstore's own start asks Amazon's home for a page it does not have, and the page
is drawn inside HomeActivity_vNext, which the Home button watch takes for a Home press. The watch is
Kotlin on the TV, so this checks the source: the storefront link keeps winning where a TV has it, the
page start falls back to the store's own start, and only Amazon's HOME_PRESSED ends the page's stay.
"""
import pathlib, unittest

SRC = pathlib.Path(__file__).resolve().parent.parent / "tv-home/android/app/src/main/java/app/couchtv/launcher"
WATCH = (SRC / "FireWatch.kt").read_text()
MAIN = (SRC / "MainActivity.kt").read_text()
LAUNCH = MAIN.split("private fun launchPackage", 1)[1].split("\n    }\n", 1)[0]
START_STORE = MAIN.split("private fun startStore", 1)[1].split("\n    }\n", 1)[0]


class FireAppstorePage(unittest.TestCase):
    def test_storefront_link_still_wins_where_the_tv_has_it(self):
        self.assertIn('"com.amazon.venezia.ade.FEATURED_LAUNCH"', LAUNCH)
        self.assertIn('pkg == "com.amazon.venezia" && store == null', LAUNCH)
        self.assertLess(LAUNCH.index("FEATURED_LAUNCH"), LAUNCH.index("FireWatch.amazonAppstore"))

    def test_page_start_keeps_the_stores_own_start_as_fallback(self):
        self.assertIn("startStore(it, launch)", LAUNCH)
        self.assertIn("catch (e: Exception)", START_STORE)
        catch = START_STORE.split("catch (e: Exception)", 1)[1]
        # the page start's own catch: the watch is told first, then the store's own start
        inner = catch.split("fallback?.let { startActivity(", 1)
        self.assertEqual(len(inner), 2)
        self.assertIn("FireWatch.storeDone()", inner[0])

    def test_watch_is_told_before_the_page_opens(self):
        self.assertLess(START_STORE.index("FireWatch.storeOpenedNow()"), START_STORE.index("postLaunch"))

    def test_page_is_opened_by_action_and_id(self):
        self.assertIn('AMAZON_NAVIGATE_NODE = "amazon.intent.action.NAVIGATE_NODE"', WATCH)
        self.assertIn('AMAZON_NODE_EXTRA = "locationID"', WATCH)
        self.assertIn('AMAZON_APPS_NODE = "apps_destination"', WATCH)
        self.assertIn("queryIntentActivities(Intent(AMAZON_NAVIGATE_NODE).setPackage(AMAZON_HOME)", WATCH)

    def test_page_is_not_a_home_press_while_open(self):
        self.assertIn("!storeStays(pkg, storeOpenedOnPurpose)", WATCH)

    def test_home_pressed_ends_the_stay(self):
        self.assertIn('AMAZON_HOME_PRESSED = "com.amazon.tv.launcher.HOME_PRESSED"', WATCH)
        self.assertIn("IntentFilter(AMAZON_HOME_PRESSED)", WATCH)
        handler = WATCH.split("private fun onAmazonHomePressed", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("storeOpenedOnPurpose = false", handler)
        self.assertIn("bringBack()", handler)
        self.assertIn("CrashGuard.standingAside", handler)

    def test_receiver_is_removed_with_the_watch(self):
        for part in ("override fun onUnbind", "override fun onDestroy"):
            body = WATCH.split(part, 1)[1].split("\n    }\n", 1)[0]
            self.assertIn("stopHomePressed()", body, part)


if __name__ == "__main__":
    unittest.main()
