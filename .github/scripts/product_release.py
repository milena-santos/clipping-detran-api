import json
import os
import re
import subprocess

from release_github import GitHub

SEMVER_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")
PLAN_MARKER = "<!-- farol-release-plan "
UNCHANGED_NOTES = "This component is unchanged in this coordinated product release."

ANALYZE_COMMITS = """
import { readFileSync } from "node:fs";
import { analyzeCommits } from "@semantic-release/commit-analyzer";

const messages = JSON.parse(readFileSync(0, "utf8"));
const commits = messages.map(message => ({ message }));
const logger = { log() {} };
const type = await analyzeCommits({}, { commits, logger });
process.stdout.write(type ?? "");
"""


def semantic_version(tag):
    match = SEMVER_TAG.fullmatch(tag)
    if match is None:
        return None
    return tuple(map(int, match.groups()))


def published_versions(releases):
    return {
        release["tag_name"]: version
        for release in releases
        if not release["draft"] and not release["prerelease"]
        if (version := semantic_version(release["tag_name"])) is not None
    }


def next_tag(previous_version, release_type):
    major, minor, patch = previous_version
    if release_type == "major":
        return f"v{major + 1}.0.0"
    if release_type == "minor":
        return f"v{major}.{minor + 1}.0"
    if release_type == "patch":
        return f"v{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unsupported release type: {release_type}")


def classify(messages):
    if not messages:
        return ""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", ANALYZE_COMMITS],
        cwd=os.environ["RELEASE_TOOLS_DIR"],
        input=json.dumps(messages),
        text=True,
        capture_output=True,
        check=True,
    )
    return result.stdout


def find_pending(releases):
    drafts = [
        release
        for release in releases
        if release["draft"] and PLAN_MARKER in (release["body"] or "")
    ]
    if len(drafts) > 1:
        raise RuntimeError(
            "Multiple coordinated release drafts exist. Inspect them before retrying."
        )
    if drafts:
        return drafts[0]
    return None


def read_plan(release):
    encoded = release["body"].split(PLAN_MARKER, 1)[1].split(" -->", 1)[0]
    plan = json.loads(encoded)
    if not all(SHA.fullmatch(plan[name]) for name in ("api_sha", "front_sha")):
        raise RuntimeError("The release plan contains an invalid commit SHA.")
    if (
        semantic_version(release["tag_name"]) is None
        or semantic_version(plan["previous_tag"]) is None
    ):
        raise RuntimeError("The release plan contains an invalid version.")
    return plan


def create_plan(github, api, front, api_releases, front_releases):
    api_versions = published_versions(api_releases)
    front_versions = published_versions(front_releases)
    if not api_versions or not front_versions:
        raise RuntimeError(
            "Both repositories need a published SemVer release to start coordination."
        )
    previous = max(api_versions, key=api_versions.get)
    if previous != max(front_versions, key=front_versions.get):
        raise RuntimeError("The latest published semantic versions differ. Reconcile them first.")

    api_sha = github.current_sha(api)
    front_sha = github.current_sha(front)
    if not github.ci_passed(api, api_sha) or not github.ci_passed(front, front_sha):
        print("Waiting for successful CI on both main commits.")
        return None

    api_previous = github.tag_sha(api, previous)
    front_previous = github.tag_sha(front, previous)
    if api_previous is None or front_previous is None:
        raise RuntimeError(f"The previous release {previous} must have a tag in both repositories.")
    messages = github.commits_between(api, api_previous, api_sha)
    messages += github.commits_between(front, front_previous, front_sha)
    release_type = classify(messages)
    if not release_type:
        print("There are no Conventional Commits that require a new release.")
        return None

    tag = next_tag(api_versions[previous], release_type)
    if github.tag_sha(api, tag) or github.tag_sha(front, tag):
        raise RuntimeError(f"{tag} already exists without a coordinated release plan.")

    plan = {"previous_tag": previous, "api_sha": api_sha, "front_sha": front_sha}
    notes = UNCHANGED_NOTES
    if api_previous != api_sha:
        notes = github.notes(api, tag, previous, api_sha)
    body = f"{PLAN_MARKER}{json.dumps(plan, sort_keys=True)} -->\n\n{notes}"
    return github.create_release(api, tag, api_sha, body, draft=True)


def publish_product(github, api, front, draft, front_releases):
    plan = read_plan(draft)
    tag = draft["tag_name"]
    github.ensure_tag(api, tag, plan["api_sha"])
    github.ensure_tag(front, tag, plan["front_sha"])
    front_release = next(
        (release for release in front_releases if release["tag_name"] == tag), None
    )
    if front_release is None:
        notes = UNCHANGED_NOTES
        if github.tag_sha(front, plan["previous_tag"]) != plan["front_sha"]:
            notes = github.notes(front, tag, plan["previous_tag"], plan["front_sha"])
        github.create_release(front, tag, plan["front_sha"], notes)
    elif front_release["draft"] or front_release["prerelease"]:
        raise RuntimeError(f"The frontend release {tag} is not a published stable release.")
    github.publish_draft(api, draft["id"])
    print(f"Published product release {tag} in {api} and {front}.")


def main():
    github = GitHub()
    api = os.environ["GITHUB_REPOSITORY"]
    front = os.environ["FRONTEND_REPOSITORY"]
    api_releases = list(github.releases(api))
    front_releases = list(github.releases(front))
    draft = find_pending(api_releases)
    if draft is None:
        draft = create_plan(github, api, front, api_releases, front_releases)
    if draft is not None:
        publish_product(github, api, front, draft, front_releases)


if __name__ == "__main__":
    main()
