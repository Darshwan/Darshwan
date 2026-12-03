import unittest
from datetime import datetime, timezone

from scripts.update_research_log import (
    build_readme_section,
    relative_time,
    render_svg,
    replace_readme_section,
)


NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


class ResearchLogTests(unittest.TestCase):
    def setUp(self):
        self.activity = {
            "latest_push": {
                "repository": "Darshwan/Hydropulse",
                "repository_url": "https://github.com/Darshwan/Hydropulse",
                "message": "Improve <solver> & tests",
                "committed_at": "2026-12-03T11:00:00Z",
                "url": "https://github.com/Darshwan/Hydropulse/commit/abc123",
            },
            "recent_pr": {
                "number": 796,
                "url": "https://github.com/Doenet/DoenetML/pull/796",
                "mergedAt": "2026-12-02T12:00:00Z",
                "repository": {"nameWithOwner": "Doenet/DoenetML"},
            },
            "stack_shift": "Web/Java/OSS -> Python, NumPy & Civil/Geotech",
        }

    def test_relative_time_uses_compact_units(self):
        self.assertEqual(relative_time("2026-12-03T11:00:00Z", NOW), "1h ago")
        self.assertEqual(relative_time("2026-12-02T12:00:00Z", NOW), "1d ago")

    def test_svg_escapes_api_text_and_uses_theme_palette(self):
        light_svg = render_svg(self.activity, "light", NOW)
        dark_svg = render_svg(self.activity, "dark", NOW)

        self.assertIn("Improve &lt;solver&gt; &amp; tests", light_svg)
        self.assertNotIn("Improve <solver>", light_svg)
        self.assertIn('fill="#f6f8fa"', light_svg)
        self.assertIn('fill="#0d1117"', dark_svg)

    def test_readme_section_includes_clickable_activity_links(self):
        section = build_readme_section(self.activity, NOW)

        self.assertIn(
            "[Improve &lt;solver&gt; &amp; tests](https://github.com/Darshwan/Hydropulse/commit/abc123)",
            section,
        )
        self.assertIn(
            "[Doenet/DoenetML#796](https://github.com/Doenet/DoenetML/pull/796) merged (1d ago)",
            section,
        )
        self.assertIn("#gh-light-mode-only", section)
        self.assertIn("#gh-dark-mode-only", section)

    def test_readme_update_preserves_content_outside_markers(self):
        section = build_readme_section(self.activity, NOW)
        readme = (
            "Intro\n"
            "<!-- RESEARCH-ENGINEERING-LOG:START -->\nold content\n"
            "<!-- RESEARCH-ENGINEERING-LOG:END -->\n"
            "Footer\n"
        )

        updated = replace_readme_section(readme, section)

        self.assertTrue(updated.startswith("Intro\n"))
        self.assertTrue(updated.endswith("Footer\n"))
        self.assertNotIn("old content", updated)
        self.assertEqual(updated.count("RESEARCH-ENGINEERING-LOG:START"), 1)


if __name__ == "__main__":
    unittest.main()
