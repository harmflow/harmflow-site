#!/usr/bin/env python3
"""Tests of check-consent.py: the site itself, which must pass, and, for each check, a copy of it with one thing broken,
which must fail and name what broke. Every copy is made here, in a temporary directory, never committed. Each break is
a replacement in the site's own files, and a test whose text is no longer there fails rather than passing on an
unbroken copy. The site itself runs the whole script, as the workflow does; a broken copy runs, in this process, only
the check that detects its break, in one Chromium the tests share, since a whole run on every copy would take minutes
each. The Checks workflow (.github/workflows/checks.yml) runs it. Without Playwright, every test that needs the browser
is skipped; the navigation check's walk and the server's errors are tested on their own, without one.

Usage: check-consent-test.py [unittest options]
"""

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "check-consent.py")
SITE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "site")
CONSENT = "scripts/consent.js"
STYLES = "styles/site.css"

HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


def load_check():
    spec = importlib.util.spec_from_file_location("check_consent", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = load_check()


@unittest.skipUnless(HAS_PLAYWRIGHT, "Playwright for Python is not installed")
class CheckConsentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright

        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.chromium = check.launch(playwright)
        cls.addClassCleanup(cls.chromium.close)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "site")
        shutil.copytree(SITE, self.root)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def replace(self, rel, old, new):
        path = os.path.join(self.root, rel)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(old, text, "the text this test breaks is no longer in %s" % rel)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))

    def assertFailsNaming(self, detecting, *needles):
        """The check detecting, run alone on the broken copy, names every needle among its problems. A crash raises
        here and fails the test, and the server's threads print a traceback of theirs on the stderr captured."""
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            problems = check.run_checks(self.chromium, self.root, (detecting,))
        self.assertNotIn("Traceback", printed.getvalue())
        found = "\n".join(problems)
        for needle in needles:
            self.assertIn(needle, found)

    def test_the_site_passes(self):
        result = subprocess.run([sys.executable, SCRIPT, self.root], capture_output=True, text=True, timeout=600)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("check-consent: ok", result.stdout)

    def test_a_tag_loaded_before_consent_fails(self):
        self.replace(CONSENT, "  function init() {\n", "  function init() {\n    startAnalytics();\n")
        self.assertFailsNaming(
            check.check_no_choice,
            "before consent: / requests https://www.googletagmanager.com/gtag/js",
        )

    def test_a_banner_that_shows_again_after_a_choice_fails(self):
        self.replace(CONSENT, "return window.localStorage.getItem(STORAGE_KEY);", "return null;")
        self.assertFailsNaming(check.check_reject, "shows the banner again after a reload, once rejected")

    def test_an_accept_that_stands_out_fails(self):
        self.replace(
            CONSENT,
            'button.className = "consent-button";',
            'button.className = "consent-button" + (option[0] === GRANTED ? " primary" : "");',
        )
        self.assertFailsNaming(check.check_no_choice, "Accept and Reject differ in prominence")

    def test_an_event_the_site_does_not_measure_fails(self):
        self.replace(CONSENT, 'gtag("js", new Date());', 'gtag("js", new Date());\n    gtag("event", "scroll");')
        self.assertFailsNaming(
            check.check_accept_and_withdraw,
            'sends ["event", "scroll"], which the site does not measure',
        )

    def test_google_signals_left_on_fails(self):
        self.replace(CONSENT, "allow_google_signals: false,", "")
        self.assertFailsNaming(check.check_accept_and_withdraw, "without turning Google signals off")

    def test_a_404_visit_not_measured_fails(self):
        self.replace("404.html", '<body data-page="not-found">', "<body>")
        self.assertFailsNaming(
            check.check_accept_and_withdraw,
            "the 404 page, at /no-such-page/, sends no page_not_found event",
        )

    def test_cookies_left_after_withdrawing_fail(self):
        self.replace(CONSENT, "    removeAnalyticsCookies();\n    window.location.reload();", "    window.location.reload();")
        self.assertFailsNaming(
            check.check_accept_and_withdraw,
            "withdraw: the analytics cookie _ga remains after withdrawing",
        )

    def test_cookies_left_on_the_registrable_domain_after_withdrawing_fail(self):
        self.replace(CONSENT, 'var domains = ["", host, "." + host];', 'var domains = [""];')
        self.assertFailsNaming(
            check.check_accept_and_withdraw,
            "withdraw: the analytics cookie _ga remains after withdrawing",
        )

    def test_a_footer_without_the_link_fails(self):
        self.replace(
            "support/index.html", '<li><a href="/privacy/#withdraw" data-consent-choice>Analytics choice</a></li>', ""
        )
        self.assertFailsNaming(check.check_no_choice, "withdraw: /support/ has no footer link that reopens the choice")

    def test_content_that_needs_javascript_fails(self):
        self.replace("privacy/index.html", '<main id="content">', '<main id="content" hidden>')
        self.assertFailsNaming(check.check_without_javascript, "without JavaScript: /privacy/ shows no content")

    def test_a_script_of_the_sites_own_fails(self):
        with open(os.path.join(self.root, "scripts", "menu.js"), "w", encoding="utf-8") as f:
            f.write("document.documentElement.dataset.menu = 'ready';\n")
        self.replace(
            "support/index.html",
            '<script src="/scripts/consent.js" defer></script>',
            '<script src="/scripts/consent.js" defer></script>\n  <script src="/scripts/menu.js" defer></script>',
        )
        self.assertFailsNaming(
            check.check_scripts,
            "scripts: /support/ loads /scripts/menu.js with no choice made",
            "scripts: /support/ holds a <script src> for /scripts/menu.js after Reject",
        )

    def test_an_inline_script_fails(self):
        self.replace("privacy/index.html", "</head>", "<script>document.title = document.title;</script>\n</head>")
        self.assertFailsNaming(check.check_scripts, "scripts: /privacy/ holds an inline <script> with no choice made")

    # The JSON-LD blocks the landing page and the docs pages carry are data, which test_the_site_passes reads; a typed
    # inline script that runs is still one.
    def test_an_inline_module_script_fails(self):
        self.replace(
            "privacy/index.html", "</head>", '<script type="module">document.title = document.title;</script>\n</head>'
        )
        self.assertFailsNaming(check.check_scripts, "scripts: /privacy/ holds an inline <script> with no choice made")

    def test_an_inline_event_handler_fails(self):
        self.replace("support/index.html", '<main id="content">', '<main id="content" onclick="void 0">')
        self.assertFailsNaming(
            check.check_scripts,
            "scripts: /support/ holds the inline event handler main onclick with no choice made",
        )

    def test_main_text_a_script_writes_fails(self):
        self.replace(
            CONSENT,
            "  function init() {\n",
            '  function init() {\n    document.querySelector("main").append(" Written by a script.");\n',
        )
        self.assertFailsNaming(
            check.check_content,
            "content: /privacy/'s main content differs without JavaScript from what it shows with it after Reject"
        )

    def test_a_page_no_other_page_links_to_fails(self):
        os.makedirs(os.path.join(self.root, "orphan"))
        shutil.copy(os.path.join(self.root, "support", "index.html"), os.path.join(self.root, "orphan", "index.html"))
        self.assertFailsNaming(
            check.check_navigation,
            "navigation: without JavaScript, /orphan/ cannot be reached by links from /",
        )

    def test_a_family_that_does_not_load_fails_naming_the_page_and_the_family(self):
        self.replace(
            STYLES,
            '"/fonts/jetbrains-mono/jetbrains-mono-latin-wght-normal.woff2"',
            '"/fonts/jetbrains-mono/missing.woff2"',
        )
        self.assertFailsNaming(
            check.check_fonts,
            "fonts: / does not load JetBrains Mono",
            "fonts: /no-such-page/ does not load JetBrains Mono",
            "/fonts/jetbrains-mono/missing.woff2, which answers 404",
        )

    def test_a_family_fetched_from_another_host_fails_naming_the_page_and_the_family(self):
        self.replace(STYLES, '"/fonts/inter/inter-latin-opsz-normal.woff2"', '"https://fonts.example.com/inter.woff2"')
        self.assertFailsNaming(
            check.check_fonts,
            "fonts: /support/ does not load Inter",
            "fonts: /support/ fetches Inter from https://fonts.example.com/inter.woff2, not from the site itself",
        )


class NavigationWalkTest(unittest.TestCase):
    """The walk behind the navigation check, on link maps of its own; it needs no browser."""

    def test_every_page_reached_from_every_start(self):
        links = {"/": ["/a/", "/b/"], "/a/": ["/"], "/b/": ["/a/"], "/404/": ["/"]}
        self.assertEqual(check.unreachable(links, ["/", "/a/", "/b/"], ["/", "/a/", "/b/", "/404/"]), [])

    def test_a_page_no_link_leads_to_is_named_with_a_start(self):
        links = {"/": ["/a/"], "/a/": ["/"], "/orphan/": ["/", "/a/"]}
        pages = ["/", "/a/", "/orphan/"]
        self.assertEqual(check.unreachable(links, pages, pages), [("/orphan/", "/")])

    def test_a_page_reached_only_one_way_is_named_with_the_start_that_misses_it(self):
        links = {"/": ["/a/"], "/a/": ["/b/"], "/b/": []}
        pages = ["/", "/a/", "/b/"]
        self.assertEqual(check.unreachable(links, pages, pages), [("/", "/a/"), ("/a/", "/b/")])

    def test_the_404_page_need_not_be_reached(self):
        links = {"/": ["/a/"], "/a/": ["/"], "/no-such-page/": ["/"]}
        self.assertEqual(check.unreachable(links, ["/", "/a/"], ["/", "/a/", "/no-such-page/"]), [])

    def test_a_link_leads_to_the_page_it_names(self):
        paths = ["/", "/docs/guide/", "/privacy/"]
        self.assertEqual(check.link_target("/privacy/#withdraw", paths), "/privacy/")
        self.assertEqual(check.link_target("/docs/guide", paths), "/docs/guide/")
        self.assertEqual(check.link_target("/docs/guide/index.html", paths), "/docs/guide/")
        self.assertEqual(check.link_target("/?ref=footer", paths), "/")
        self.assertIsNone(check.link_target("/og-image.png", paths))


class ServerTest(unittest.TestCase):
    """The check's server, on an error raised while it answers; it needs no browser."""

    def printed_on(self, error):
        server = check.Server(("127.0.0.1", 0), check.Handler)
        self.addCleanup(server.server_close)
        printed = io.StringIO()
        with contextlib.redirect_stderr(printed):
            try:
                raise error
            except Exception:
                server.handle_error(None, ("127.0.0.1", 0))
        return printed.getvalue()

    def test_a_request_the_browser_dropped_prints_nothing(self):
        self.assertEqual(self.printed_on(BrokenPipeError(32, "Broken pipe")), "")
        self.assertEqual(self.printed_on(ConnectionResetError(104, "Connection reset by peer")), "")

    def test_any_other_error_prints_its_traceback(self):
        self.assertIn("Traceback", self.printed_on(ValueError("not a connection error")))


class ReportTest(unittest.TestCase):
    """How a run ends, the problems found named on stderr and the exit status; the browser tests run the checks alone,
    and only the site's own run reaches this through the script, so it is tested here, without a browser."""

    def reported(self, problems):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = check.report(problems, ["/", "/no-such-page/"])
        return status, out.getvalue(), err.getvalue()

    def test_problems_are_each_named_and_exit_1(self):
        status, out, err = self.reported(["fonts: / does not load Inter", "navigation: /a/ cannot be reached"])
        self.assertEqual(status, 1)
        self.assertEqual(out, "")
        self.assertEqual(
            err,
            "check-consent: fonts: / does not load Inter\n"
            "check-consent: navigation: /a/ cannot be reached\n"
            "check-consent: 2 problems\n",
        )

    def test_no_problem_exits_0_and_says_so(self):
        status, out, err = self.reported([])
        self.assertEqual(status, 0)
        self.assertTrue(out.startswith("check-consent: ok: 2 paths"), out)
        self.assertEqual(err, "")


if __name__ == "__main__":
    unittest.main()
