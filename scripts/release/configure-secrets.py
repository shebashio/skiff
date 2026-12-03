#!/usr/bin/env python3
"""Run in your own terminal to provision the GitHub release environment."""
import argparse
import base64
import getpass
import json
import subprocess
from pathlib import Path

# Include patterns that cover every v* tag, not just some of them.
WHOLE_RELEASE_PATTERNS = {"~ALL", "refs/tags/*", "refs/tags/**", "refs/tags/**/*", "refs/tags/v*", "refs/tags/v**"}
# GitHub's ids for the built-in repository roles that may bypass a ruleset
# for release maintainers; Write is 4, and custom roles have others.
MAINTAIN_ROLE, ADMIN_ROLE = 2, 5


def broad_bypass(actor):
    """True for a bypass that lets more than release maintainers move v* tags."""
    kind = actor.get("actor_type")
    if kind == "DeployKey":
        # Every deploy key with write access, whoever holds it.
        return True
    if kind == "RepositoryRole":
        # Write, a custom role, or anything but Maintain and Admin.
        return actor.get("actor_id") not in (MAINTAIN_ROLE, ADMIN_ROLE)
    # Organization admins, or a user, team or GitHub App chosen by name.
    return False


def gh_api(path):
    """GET a GitHub API path through gh; None if it fails (for example, 404)."""
    result = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return json.loads(result.stdout) if result.returncode == 0 else None


# Characters that make a ref pattern match more than its own text.
GLOB = set("*?[\\{")


def may_exclude_release_tags(pattern):
    """False only when `pattern` provably can't match a v* tag; anything unsure counts as excluding."""
    if pattern == "~ALL":
        return True
    if pattern.startswith("refs/tags/"):
        first = pattern[len("refs/tags/"):][:1]
        # Only a literal first letter other than "v" rules every v* tag out.
        return not (first and first != "v" and first not in GLOB)
    # Elsewhere (refs/**, **/*, refs/*/v*): only a plain name can't match a tag.
    return any(c in GLOB for c in pattern)


def protects_release_tags(ruleset):
    """True if an active tag ruleset stops non-maintainers creating, moving or deleting every v* tag."""
    names = ruleset.get("conditions", {}).get("ref_name", {})
    rules = {rule.get("type") for rule in ruleset.get("rules", [])}
    # A bypass list that can't be read can't be checked.
    bypass = ruleset.get("bypass_actors")
    return (ruleset.get("target") == "tag" and ruleset.get("enforcement") == "active"
            and any(p in WHOLE_RELEASE_PATTERNS for p in names.get("include", []))
            and not any(may_exclude_release_tags(p) for p in names.get("exclude", []))
            and {"creation", "update", "deletion"} <= rules
            and bypass is not None and not any(broad_bypass(actor) for actor in bypass))


def release_protection_problems(repository, api=gh_api):
    """What is missing that stops a pushed tag alone from reaching the signing secrets.

    The workflow's own "tag must be on main" check runs from the tagged commit,
    so whoever pushes a tag also chooses that check. Only GitHub-side settings
    hold: who may create v* tags, and a reviewer before each signing job.
    """
    env = api(f"repos/{repository}/environments/release")
    if env is None:
        return ["create the release environment with tag-only deployment access first; see RELEASES.md"]
    problems = []
    policy = env.get("deployment_branch_policy") or {}
    if not policy.get("custom_branch_policies"):
        problems.append("release environment must restrict deployment refs; see RELEASES.md")
    else:
        allowed = api(f"repos/{repository}/environments/release/deployment-branch-policies?per_page=100") or {}
        if allowed.get("total_count") != 1 or [(rule.get("type"), rule.get("name")) for rule in allowed.get("branch_policies", [])] != [("tag", "v*")]:
            problems.append("release environment must allow only the v* tag pattern, with no branches")
    reviews = [rule for rule in env.get("protection_rules", []) if rule.get("type") == "required_reviewers"]
    if not any(rule.get("reviewers") for rule in reviews):
        problems.append("release environment must require a reviewer before signing jobs run; see RELEASES.md")
    elif not all(rule.get("prevent_self_review") for rule in reviews):
        problems.append("release environment must prevent self-review, so whoever pushed a tag cannot approve its run alone")
    # On by default, and every admin could then skip the reviewer. Missing counts as on.
    if env.get("can_admins_bypass", True):
        problems.append("release environment must not let administrators bypass its protection rules "
                        "(untick \"Allow administrators to bypass configured protection rules\"); see RELEASES.md")
    summaries = api(f"repos/{repository}/rulesets?includes_parents=true&per_page=100") or []
    tag_rulesets = (api(f"repos/{repository}/rulesets/{summary['id']}?includes_parents=true") or {} for summary in summaries if summary.get("target") == "tag")
    if not any(protects_release_tags(ruleset) for ruleset in tag_rulesets):
        problems.append("add an active tag ruleset for refs/tags/v* that restricts creations, updates and deletions, "
                        "with only release maintainers in its bypass list (not the Write role, a custom role or deploy keys); see RELEASES.md")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("certificate", type=Path, nargs="?", help="encrypted .p12 containing only the Skiff Developer ID identity")
    parser.add_argument("api_key", type=Path, nargs="?", help="App Store Connect API key (AuthKey_<key id>.p8) with the Developer role, used for notarization")
    parser.add_argument("--repository", default="shebashio/skiff")
    parser.add_argument("--check", action="store_true", help="only check the release environment and tag ruleset; upload nothing")
    args = parser.parse_args()
    if not args.check and (args.certificate is None or args.api_key is None):
        parser.error("the certificate and the API key are required unless --check is given")
    # Before any prompt: no secret is uploaded to an unprotected environment.
    problems = release_protection_problems(args.repository)
    if problems:
        parser.exit(2, "".join(f"{parser.prog}: {problem}\n" for problem in problems))
    if args.check:
        print("Release environment and tag ruleset protect the signing secrets.")
        return
    certificate = args.certificate.read_bytes()
    if not certificate or len(base64.b64encode(certificate)) > 48000:
        parser.error("certificate must be a nonempty .p12 smaller than GitHub's secret limit")
    password = getpass.getpass("P12 export password: ")
    if not password:
        parser.error("use a password-protected P12")
    # Check the certificate without printing its contents or exporting its key.
    command = ["openssl", "pkcs12", "-in", str(args.certificate), "-clcerts", "-nokeys", "-passin", "stdin"]
    result = subprocess.run(command, input=password + "\n", capture_output=True, text=True)
    # Keychain Access can use RC2 for the certificate bag. OpenSSL 3+ keeps
    # that reader in its legacy provider; no private key is decoded here.
    if result.returncode and "unsupported" in result.stderr.lower():
        result = subprocess.run(command[:2] + ["-legacy"] + command[2:], input=password + "\n", capture_output=True, text=True)
    if result.returncode:
        parser.error("could not decrypt the P12 certificate with that password")
    subject = subprocess.run(["openssl", "x509", "-noout", "-subject"], input=result.stdout, capture_output=True, text=True, check=True).stdout
    if "Developer ID Application:" not in subject:
        parser.error("P12 must contain a Developer ID Application certificate")
    api_key = args.api_key.read_bytes()
    if b"-----BEGIN PRIVATE KEY-----" not in api_key or len(api_key) > 4096:
        parser.error("API key must be the .p8 private key downloaded from App Store Connect")
    # Apple names the download AuthKey_<key id>.p8.
    suggested = args.api_key.stem.removeprefix("AuthKey_") if args.api_key.stem.startswith("AuthKey_") else ""
    key_id = input(f"API key ID [{suggested}]: ").strip() or suggested
    issuer_id = input("API issuer ID: ").strip()
    if not key_id or not issuer_id:
        parser.error("the key ID and issuer ID are required; both are shown beside the key in App Store Connect")
    secrets = {"APPLE_CERTIFICATE_P12_BASE64": base64.b64encode(certificate).decode(),
               "APPLE_CERTIFICATE_PASSWORD": password,
               "APPLE_API_KEY_P8_BASE64": base64.b64encode(api_key).decode(),
               "APPLE_API_KEY_ID": key_id, "APPLE_API_ISSUER_ID": issuer_id}
    for name, value in secrets.items():
        subprocess.run(["gh", "secret", "set", name, "--repo", args.repository, "--env", "release"], input=value, text=True, check=True)
    print("Release signing secrets saved. Each value was passed to gh through stdin, not command arguments.")


if __name__ == "__main__":
    main()
