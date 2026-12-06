import unittest
from unittest.mock import Mock, patch

import product_release
from release_github import GitHub

API = "owner/api"
FRONT = "owner/front"
OLD_API = "a" * 40
OLD_FRONT = "b" * 40
NEW_API = "c" * 40
NEW_FRONT = "d" * 40
BASELINE = {"tag_name": "v1.0.0", "draft": False, "prerelease": False}
DRAFT = {
    "id": 10,
    "tag_name": "v1.1.0",
    "draft": True,
    "body": (
        f'{product_release.PLAN_MARKER}{{"previous_tag":"v1.0.0",'
        f'"api_sha":"{NEW_API}","front_sha":"{NEW_FRONT}"}} -->'
    ),
}


class ProductReleaseTests(unittest.TestCase):
    def test_includes_commits_from_both_repositories(self):
        github = Mock(spec=GitHub)
        github.current_sha.side_effect = [NEW_API, NEW_FRONT]
        github.ci_passed.return_value = True
        github.tag_sha.side_effect = [OLD_API, OLD_FRONT, None, None]
        github.commits_between.side_effect = [["fix: retry"], ["feat: show coverage"]]
        github.notes.return_value = "Changes"
        with patch("product_release.classify", return_value="minor") as classify:
            product_release.create_plan(github, API, FRONT, [BASELINE], [BASELINE])

        classify.assert_called_once_with(["fix: retry", "feat: show coverage"])
        args, kwargs = github.create_release.call_args
        self.assertEqual(args[:3], (API, "v1.1.0", NEW_API))
        self.assertIn(NEW_FRONT, args[3])
        self.assertEqual(kwargs, {"draft": True})

    def test_waits_when_either_main_build_is_not_ready(self):
        github = Mock(spec=GitHub)
        github.current_sha.side_effect = [NEW_API, NEW_FRONT]
        github.ci_passed.side_effect = [True, False]

        self.assertIsNone(product_release.create_plan(github, API, FRONT, [BASELINE], [BASELINE]))
        github.create_release.assert_not_called()

    def test_retries_without_republishing_the_frontend(self):
        github = Mock(spec=GitHub)
        github.tag_sha.return_value = OLD_FRONT
        github.publish_draft.side_effect = [RuntimeError("Temporary error"), None]

        with self.assertRaisesRegex(RuntimeError, "Temporary error"):
            product_release.publish_product(github, API, FRONT, DRAFT, [])
        published_front = {"tag_name": "v1.1.0", "draft": False, "prerelease": False}
        product_release.publish_product(github, API, FRONT, DRAFT, [published_front])

        self.assertEqual(github.create_release.call_count, 1)
        self.assertEqual(github.publish_draft.call_count, 2)
        github.ensure_tag.assert_any_call(API, "v1.1.0", NEW_API)
        github.ensure_tag.assert_any_call(FRONT, "v1.1.0", NEW_FRONT)

    def test_refuses_to_use_a_tag_that_points_to_another_commit(self):
        github = GitHub.__new__(GitHub)
        with (
            patch.object(github, "tag_sha", return_value=OLD_API),
            patch.object(github, "request") as request,
            self.assertRaisesRegex(RuntimeError, "already points to another commit"),
        ):
            github.ensure_tag(API, "v1.1.0", NEW_API)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
