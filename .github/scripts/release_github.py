import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class GitHub:
    def __init__(self):
        self.token = os.environ["PRODUCT_RELEASE_TOKEN"]
        if not self.token:
            raise RuntimeError("Configure PRODUCT_RELEASE_TOKEN to publish the product release.")

    def request(self, path, *, method="GET", payload=None, optional=False):
        request = Request(
            f"https://api.github.com/repos/{path}",
            data=None if payload is None else json.dumps(payload).encode(),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as exc:
            if optional and exc.code == 404:
                return None
            raise RuntimeError(f"GitHub API {method} {path} returned HTTP {exc.code}.") from exc

    def releases(self, repo):
        page = 1
        while True:
            releases = self.request(f"{repo}/releases?per_page=100&page={page}")
            yield from releases
            if len(releases) < 100:
                return
            page += 1

    def current_sha(self, repo):
        return self.request(f"{repo}/branches/main")["commit"]["sha"]

    def ci_passed(self, repo, sha):
        runs = self.request(
            f"{repo}/actions/workflows/ci.yml/runs?branch=main&event=push&head_sha={sha}&per_page=1"
        )["workflow_runs"]
        return bool(runs and runs[0]["conclusion"] == "success")

    def tag_sha(self, repo, tag):
        ref = self.request(f"{repo}/git/ref/tags/{tag}", optional=True)
        if ref is None:
            return None
        target = ref["object"]
        while target["type"] == "tag":
            target = self.request(f"{repo}/git/tags/{target['sha']}")["object"]
        if target["type"] != "commit":
            raise RuntimeError(f"{repo} {tag} does not point to a commit.")
        return target["sha"]

    def ensure_tag(self, repo, tag, sha):
        existing = self.tag_sha(repo, tag)
        if existing is None:
            self.request(
                f"{repo}/git/refs",
                method="POST",
                payload={"ref": f"refs/tags/{tag}", "sha": sha},
            )
        elif existing != sha:
            raise RuntimeError(f"{repo} {tag} already points to another commit.")

    def commits_between(self, repo, previous_sha, sha):
        if previous_sha == sha:
            return []
        messages = []
        page = 1
        while True:
            comparison = self.request(
                f"{repo}/compare/{previous_sha}...{sha}?per_page=100&page={page}"
            )
            if comparison["behind_by"]:
                raise RuntimeError(f"{repo} main does not contain the previous release.")
            commits = comparison["commits"]
            messages.extend(commit["commit"]["message"] for commit in commits)
            if len(messages) == comparison["total_commits"]:
                return messages
            if not commits:
                raise RuntimeError(f"GitHub returned an incomplete commit history for {repo}.")
            page += 1

    def notes(self, repo, tag, previous_tag, sha):
        result = self.request(
            f"{repo}/releases/generate-notes",
            method="POST",
            payload={"tag_name": tag, "previous_tag_name": previous_tag, "target_commitish": sha},
        )
        return result["body"]

    def create_release(self, repo, tag, sha, body, *, draft=False):
        return self.request(
            f"{repo}/releases",
            method="POST",
            payload={
                "tag_name": tag,
                "target_commitish": sha,
                "name": tag,
                "body": body,
                "draft": draft,
                "make_latest": "false" if draft else "true",
            },
        )

    def publish_draft(self, repo, release_id):
        self.request(
            f"{repo}/releases/{release_id}",
            method="PATCH",
            payload={"draft": False, "make_latest": "true"},
        )
