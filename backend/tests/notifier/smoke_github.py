import os
from backend.app.infrastructure.github.client import (
    GitHubClient,
    GitHubConfig,
)

def main():
    token = os.environ.get("GITHUB_TOKEN")

    if not token:
        raise RuntimeError(
            "GITHUB_TOKEN non configurato. "
            "Impostalo in PowerShell prima di avviare il test."
        )

    config = GitHubConfig(
        owner="AngeloLucarella",
        repo="ContractChain-API-Specs",
        token=token,
    )

    with GitHubClient(config) as client:
        main_sha = client.ref("main")

        if main_sha is None:
            raise RuntimeError("Branch main non trovato")

        print("Repository:", config.full_name)
        print("Commit main:", main_sha)
        print("Test GitHub: PASSED")


if __name__ == "__main__":
    main()
