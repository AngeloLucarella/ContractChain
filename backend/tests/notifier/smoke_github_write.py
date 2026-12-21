import os
from uuid import uuid4
from backend.app.infrastructure.github.client import (
    GitHubClient,
    GitHubConfig,
)


def main():
    token = os.environ.get("GITHUB_TOKEN")

    if not token:
        raise RuntimeError("GITHUB_TOKEN non configurato")

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    test_id = uuid4().hex[:12]
    branch = f"smoke/i10-{test_id}"
    path = f"smoke-tests/i10-{test_id}.txt"

    with GitHubClient(config) as github:
    
        base_sha = github.ref("main")

        if base_sha is None:
            raise RuntimeError("Branch main non trovato")

        github.create_branch(branch, base_sha)

        content = (
            "ContractChain I-10 GitHub integration test\n"
            f"Test ID: {test_id}\n"
            "This is not an OpenAPI specification.\n"
        ).encode("utf-8")

        commit_sha = github.write_commit(
            parent_sha=base_sha,
            files={path: content},
            message=f"test(i-10): GitHub smoke {test_id}",
        )

        github.update_branch(branch, commit_sha)

        actual_sha = github.ref(branch)

        if actual_sha != commit_sha:
            raise RuntimeError(
                "Il commit del branch non corrisponde"
            )

        saved_file = github.read_file(path, commit_sha)

        if saved_file != content:
            raise RuntimeError(
                "Il file GitHub non corrisponde"
            )

        changed = github.changed_paths(
            base_sha,
            commit_sha,
        )

        if changed != {path}:
            raise RuntimeError(
                f"Diff inatteso: {changed}"
            )

        pr = github.create_pull_request(
            branch=branch,
            title=f"[SMOKE TEST] ContractChain I-10 {test_id}",
            body=(
                "Test di integrazione GitHub I-10.\n\n"
                "Questa Pull Request non rappresenta una "
                "proposta di governance.\n"
                "Non effettuare il merge.\n\n"
                f"Base commit: {base_sha}\n"
                f"Candidate commit: {commit_sha}\n"
            ),
        )

        verified = github.pull_request(pr["number"])

        if (
            verified["state"] != "open"
            or verified["head"]["sha"] != commit_sha
            or verified["base"]["ref"] != "main"
        ):
            raise RuntimeError(
                "Pull Request non coerente con il commit"
            )

        if github.ref("main") != base_sha:
            raise RuntimeError(
                "main è cambiato durante il test: "
                "verificare prima di procedere"
            )

        print("\nGITHUB WRITE SMOKE TEST: PASSED")
        print("Repository:", config.full_name)
        print("Branch:", branch)
        print("Base commit:", base_sha)
        print("Candidate commit:", commit_sha)
        print("Pull Request:", verified["html_url"])
        print("Main: invariato")
        print("PR: OPEN, non merged")


if __name__ == "__main__":
    main()
