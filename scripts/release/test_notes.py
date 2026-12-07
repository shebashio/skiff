import tempfile
import unittest
from pathlib import Path

from notes import NOTES, every_change, notes_path, previous_tag, problems, render, subject_line


class NotesTest(unittest.TestCase):
    TAGS = ["v0.1.0-rc.2", "v0.1.0-rc.3", "v0.1.0", "v0.1.1", "v0.1.2", "v0.2.0-rc.1", "nightly", "v1"]
    GOOD = "## New\n- **Sizes**: a `Size` column.\n\n## Fixed\n- One thing.\n"

    def test_a_release_compares_with_the_release_before_it(self):
        self.assertEqual(previous_tag(self.TAGS, "0.1.2"), "v0.1.1")
        self.assertEqual(previous_tag(self.TAGS, "0.1.1"), "v0.1.0")
        # A final release skips its own candidates back to the last final one.
        self.assertEqual(previous_tag(self.TAGS, "0.2.0"), "v0.1.2")
        # A candidate compares with whatever came just before it.
        self.assertEqual(previous_tag(self.TAGS, "0.2.0-rc.2"), "v0.2.0-rc.1")
        self.assertEqual(previous_tag(self.TAGS, "0.1.0-rc.10"), "v0.1.0-rc.3")
        # The first final release has only candidates before it.
        self.assertEqual(previous_tag(self.TAGS[:2], "0.1.0"), "v0.1.0-rc.3")
        self.assertIsNone(previous_tag(["nightly"], "0.1.0"))

    def test_every_release_file_in_the_repository_is_valid(self):
        files = [p for p in NOTES.glob("*.md") if p.name != "README.md"]
        self.assertTrue(files)
        for path in files:
            self.assertEqual(problems(path.read_text()), [], path.name)

    def test_a_candidate_uses_its_release_notes_and_a_release_needs_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "0.2.0.md").write_text(self.GOOD)
            self.assertEqual(notes_path("0.2.0", root).name, "0.2.0.md")
            self.assertEqual(notes_path("0.2.0-rc.1", root).name, "0.2.0.md")
            (root / "0.2.0-rc.1.md").write_text(self.GOOD)
            self.assertEqual(notes_path("0.2.0-rc.1", root).name, "0.2.0-rc.1.md")
            with self.assertRaisesRegex(ValueError, "write docs/release-notes/0.2.1.md"):
                notes_path("0.2.1", root)
            with self.assertRaises(ValueError):
                notes_path("../0.2.0", root)

    def test_notes_are_headings_and_plain_lines_only(self):
        self.assertEqual(problems(self.GOOD), [])
        for bad, why in (
            ("- no heading\n", "under one"),
            ("## New\nA paragraph.\n", "every line is a heading"),
            ("## Changed\n- x\n", "the headings are"),
            ("## Fixed\n- x\n## New\n- y\n", "comes before"),
            ("## New\n- x\n## New\n- y\n", "twice"),
            ("## New\n", "say what the release brings"),
            ("## New\n- see [this](https://example.com)\n", "a link or picture"),
            ("## New\n- see https://example.com\n", "a link or picture"),
            ("## New\n- ![x](y)\n", "a link or picture"),
            ("## New\n- <img src=x onerror=y>\n", "HTML"),
            ("## New\n- thanks @someone\n", "@mention"),
            ("## New\n- an **unclosed bold\n", "unclosed"),
            ("## New\n- " + "x" * 500 + "\n", "longer than 400"),
            ("## New\n" + "- a line of notes\n" * 500, "longer than 6000"),
        ):
            self.assertTrue(any(why in p for p in problems(bad)), (bad[:40], problems(bad)))
        # An address inside code, as in `user@host`, mentions nobody.
        self.assertEqual(problems("## New\n- `skiff share user@host` works\n"), [])

    def test_a_commit_subject_is_shown_as_text_whatever_it_holds(self):
        line = subject_line("feat(ui): show <b>sizes</b> for @octocat [x](http://evil) `a` (#17)", "shebashio/skiff")
        self.assertTrue(line.endswith(" ([#17](https://github.com/shebashio/skiff/pull/17))"))
        text = line[: line.rindex(" ([#17]")]
        self.assertNotIn("<", text)
        self.assertNotIn("@", text)
        self.assertNotIn("[x](", text)
        self.assertIn("&lt;b&gt;sizes&lt;/b&gt;", text)
        self.assertIn("&#64;octocat", text)
        self.assertEqual(subject_line("docs: say more", "shebashio/skiff"), "- docs: say more")
        self.assertLess(len(subject_line("x" * 1000, "shebashio/skiff")), 200)

    def test_every_change_lists_subjects_and_links_the_comparison(self):
        text = every_change(["feat(ui): sizes (#17)", "docs: more"], "shebashio/skiff", "v0.1.0", "v0.1.1")
        self.assertIn("## Every change since v0.1.0", text)
        self.assertIn("- feat(ui): sizes ([#17](https://github.com/shebashio/skiff/pull/17))", text)
        self.assertIn("[v0.1.0…v0.1.1](https://github.com/shebashio/skiff/compare/v0.1.0...v0.1.1)", text)
        self.assertIn("No changes to Skiff itself", every_change([], "shebashio/skiff", "v0.1.1", "v0.1.2"))
        self.assertEqual(every_change(["x"], "shebashio/skiff", None, "v0.1.0"), "")

    def test_a_release_page_has_its_notes_and_how_to_verify(self):
        text = render("1.2.3", "shebashio/skiff", "a" * 40, True, self.GOOD, "## Every change since v1.2.2\n\n- a thing\n")
        for wanted in (
            "## What's new", "### New", "### Fixed", "- **Sizes**: a `Size` column.", "## Every change since v1.2.2",
            "## Downloads", "## Updating", "## Verifying a download",
            "Skiff-1.2.3-arm64.dmg", "skiff_1.2.3_amd64.deb", "Developer ID signed and notarized",
            "SHA256SUMS", "--source-ref refs/tags/v1.2.3", "--signer-workflow shebashio/skiff/.github/workflows/release.yml",
            "--predicate-type https://cyclonedx.org/bom", "--predicate-type https://spdx.dev/Document/v2.3",
            "Skiff-1.2.3.cdx.json", "Skiff-1.2.3.spdx.json", "a" * 40, "spctl --assess",
        ):
            self.assertIn(wanted, text)
        self.assertLess(text.index("## What's new"), text.index("## Every change"))
        self.assertLess(text.index("## Every change"), text.index("## Downloads"))
        self.assertNotIn("\n## New", text)

    def test_a_test_build_says_it_is_one_and_offers_no_update(self):
        text = render("0.0.0-ci.7", "shebashio/skiff", "b" * 40, False)
        self.assertIn("a test build, not for installing", text)
        for absent in ("## Updating", "spctl", "## What's new", "## Every change"):
            self.assertNotIn(absent, text)


class DeclaredTest(unittest.TestCase):
    PINS = ('pub const DOCKER_CLI: (&str, &str) = ("29.9.2", "aa");\n'
            'pub const X86_DOCKER_CLI: (&str, &str) = ("29.9.2", "bb");\n'
            'pub const LINUX_ARM64_DOCKER_CLI: (&str, &str) = ("29.9.2", "cc");\n'
            'pub const COMPOSE: (&str, &str) = ("v5.6.1", "dd");\n'
            'pub const WIN_ARM64_DOCKER_SRC: DockerSource = DockerSource {\n    version: "29.9.2",\n')

    def test_every_platforms_docker_cli_pin_is_read(self):
        from sbom_declared import docker_versions
        self.assertEqual(docker_versions(self.PINS), ["29.9.2"])
        # One platform moves ahead: both versions are in the SBOM.
        self.assertEqual(docker_versions(self.PINS.replace('LINUX_ARM64_DOCKER_CLI: (&str, &str) = ("29.9.2"', 'LINUX_ARM64_DOCKER_CLI: (&str, &str) = ("29.10.0"')), ["29.9.2", "29.10.0"])
        self.assertEqual(docker_versions(self.PINS.replace('version: "29.9.2"', 'version: "29.9.3"')), ["29.9.2", "29.9.3"])

    def test_the_repositorys_pins_are_found_and_only_what_ships_is_declared(self):
        from notes import ROOT
        from sbom_declared import add_cyclonedx, add_spdx, declared
        both = declared(ROOT)
        self.assertEqual([i["name"] for i in both][0], "linux")
        self.assertIn("docker-cli", [i["name"] for i in both])
        self.assertEqual(declared(ROOT, kernel=False, docker=False), [])
        self.assertEqual([i["name"] for i in declared(ROOT, kernel=False)], ["docker-cli"] * (len(both) - 1))
        bom, doc = add_cyclonedx({}, both), add_spdx({"relationships": [{"relationshipType": "DESCRIBES", "relatedSpdxElement": "SPDXRef-root"}]}, both)
        self.assertEqual(len(bom["components"]), len(both))
        self.assertEqual(len(doc["packages"]), len(both))
        self.assertEqual(doc["relationships"][-1], {"spdxElementId": "SPDXRef-root", "relatedSpdxElement": doc["packages"][-1]["SPDXID"], "relationshipType": "CONTAINS"})
        # Adding twice changes nothing.
        self.assertEqual(len(add_cyclonedx(bom, both)["components"]), len(both))
        self.assertEqual(len(add_spdx(doc, both)["packages"]), len(both))


if __name__ == "__main__":
    unittest.main()
