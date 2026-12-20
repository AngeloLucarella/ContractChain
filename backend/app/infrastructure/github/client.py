from __future__ import annotations
import base64
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
import httpx

_SHA = re.compile(r"[0-9a-f]{40}")
_REPO = re.compile(r"[A-Za-z0-9_.-]+")


class GitHubError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.code, self.status, self.retry_after = code, status, retry_after


@dataclass(frozen=True)
class GitHubConfig:
    owner: str
    repo: str
    token: str
    base_branch: str = "main"
    api_version: str = "2026-03-10"
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not (_REPO.fullmatch(self.owner) and _REPO.fullmatch(self.repo)):
            raise ValueError("Invalid repository identity")
        if not self.token.strip():
            raise ValueError("Missing GitHub token")
        if self.base_branch != "main":
            raise ValueError("Only the approved base branch 'main' is supported")
        if self.timeout_seconds <= 0:
            raise ValueError("Invalid GitHub timeout")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", self.api_version):
            raise ValueError("Invalid GitHub API version")

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


class GitHubClient:

    def __init__(self, config: GitHubConfig, http: httpx.Client | None = None):
        self.config = config
        self._owns_http = http is None
        self.http = http or httpx.Client(
            base_url="https://api.github.com",
            timeout=config.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
        )
        self.root = f"/repos/{quote(config.owner, safe='')}/{quote(config.repo, safe='')}"

    def close(self) -> None:
        if self._owns_http:
            self.http.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def request(self, method: str, suffix: str, *, json: dict | None = None,
                params: dict | None = None, not_found_ok: bool = False) -> dict | list | None:
        
        is_compare_endpoint = re.fullmatch(r"/compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40}", suffix) is not None

        if (
            not suffix.startswith("/")
            or "?" in suffix
            or (".." in suffix and not is_compare_endpoint)
        ):
            raise ValueError("Unsafe GitHub endpoint")

        try:
            response = self.http.request(
                method, self.root + suffix, json=json, params=params,
                headers={
                    "Authorization": f"Bearer {self.config.token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": self.config.api_version,
                },
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise GitHubError("GITHUB_OUTCOME_UNKNOWN" if method != "GET" else "GITHUB_UNAVAILABLE",
                              "GitHub transport failure; reconcile before retry") from exc
        if response.status_code == 404 and not_found_ok:
            return None
        if response.status_code >= 400:
            retry = response.headers.get("Retry-After")
            wait = float(retry) if retry and retry.isdigit() else None
            rate = response.status_code == 429 or (
                response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0"
            )
            code = ("GITHUB_RATE_LIMITED" if rate else
                    "GITHUB_PERMISSION_DENIED" if response.status_code in (401, 403) else
                    "GITHUB_CONFLICT" if response.status_code in (409, 422) else
                    "GITHUB_UNAVAILABLE" if response.status_code >= 500 else "GITHUB_API_ERROR")
            raise GitHubError(code, f"GitHub HTTP {response.status_code}",
                              status=response.status_code, retry_after=wait)
        try:
            return response.json() if response.content else {}
        except ValueError as exc:
            raise GitHubError("GITHUB_BAD_RESPONSE", "Invalid JSON response from GitHub") from exc

    @staticmethod
    def _sha(value: str) -> str:
        if not _SHA.fullmatch(value):
            raise ValueError("Invalid Git SHA")
        return value

    @staticmethod
    def _ref(value: str) -> str:
        if not value or not re.fullmatch(r"[A-Za-z0-9_./-]+", value) or ".." in value or "//" in value:
            raise ValueError("Invalid Git ref")
        return value

    def ref(self, branch: str) -> str | None:
        branch = self._ref(branch)
        obj = self.request("GET", f"/git/ref/heads/{quote(branch, safe='/')}", not_found_ok=True)
        return self._sha(obj["object"]["sha"]) if obj else None

    def commit(self, sha: str) -> dict:
        return self.request("GET", f"/git/commits/{self._sha(sha)}")

    def tree(self, sha: str) -> dict:
        return self.request("GET", f"/git/trees/{self._sha(sha)}")

    def read_file(self, path: str, commit_sha: str) -> bytes | None:
        
        if not path or any(p in ("", ".", "..") for p in path.split("/")):
            raise ValueError("Invalid repository file path")
        obj = self.request("GET", "/contents/" + quote(path, safe="/"),
                           params={"ref": self._sha(commit_sha)}, not_found_ok=True)
        if obj is None:
            return None
        if not isinstance(obj, dict) or obj.get("type") != "file" or obj.get("encoding") != "base64":
            raise GitHubError("GITHUB_BAD_RESPONSE", "Expected base64 GitHub file")
        try:
            return base64.b64decode(obj["content"], validate=False)
        except (ValueError, KeyError) as exc:
            raise GitHubError("GITHUB_BAD_RESPONSE", "Invalid GitHub file encoding") from exc


    def commits_for_path(self, path: str, *, ref: str = "main") -> list[str]:
        if not path or any(
            part in ("", ".", "..")
            for part in path.split("/")
        ):
            raise ValueError("Invalid repository path")
        result = []
        for page in range(1, 101):
            batch = self.request(
                "GET",
                "/commits",
                params={
                    "sha": self._ref(ref),
                    "path": path,
                    "per_page": 100,
                    "page": page,
                },
            )
            if not isinstance(batch, list):
                raise GitHubError(
                    "GITHUB_BAD_RESPONSE",
                    "Expected commit history list",
                )
            result.extend(self._sha(item["sha"]) for item in batch)

            if len(batch) < 100:
                return result

        raise GitHubError(
            "GITHUB_BAD_RESPONSE",
            "Commit history pagination limit exceeded",
        )

    def write_commit(self, *, parent_sha: str, files: dict[str, bytes], message: str) -> str:
        parent = self.commit(self._sha(parent_sha))
        base_tree = self._sha(parent["tree"]["sha"])
        entries = []
        for path, content in sorted(files.items()):
            if not path or any(p in ("", ".", "..") for p in path.split("/")):
                raise ValueError("Unsafe Git path")
            blob = self.request("POST", "/git/blobs", json={
                "content": base64.b64encode(content).decode("ascii"), "encoding": "base64",
            })
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": self._sha(blob["sha"])})
        tree = self.request("POST", "/git/trees", json={"base_tree": base_tree, "tree": entries})
        commit = self.request("POST", "/git/commits", json={
            "message": message, "tree": self._sha(tree["sha"]), "parents": [parent_sha],
        })
        return self._sha(commit["sha"])

    def changed_paths(self, base_sha: str, head_sha: str) -> set[str]:
        
        base = self._sha(base_sha)
        head = self._sha(head_sha)
        result = self.request("GET", f"/compare/{base}...{head}")
        files = result.get("files")
        if result.get("too_large") or not isinstance(files, list) or len(files) >= 300:
            raise GitHubError("GITHUB_BAD_RESPONSE", "Git comparison incomplete")
        return {f["filename"] for f in files}

    def create_branch(self, branch: str, from_sha: str) -> None:
        self.request("POST", "/git/refs", json={"ref": "refs/heads/" + self._ref(branch),
                                                   "sha": self._sha(from_sha)})

    def update_branch(self, branch: str, sha: str) -> None:
        # Never force. Caller verifies parent/current ref before invoking.
        self.request("PATCH", "/git/refs/heads/" + quote(self._ref(branch), safe="/"),
                     json={"sha": self._sha(sha), "force": False})

    def pull_requests(self, head_branch: str, *, base: str = "main") -> list[dict]:
        results: list[dict] = []
        for page in range(1, 101):
            batch = self.request("GET", "/pulls", params={"state": "all", "head":
                        f"{self.config.owner}:{self._ref(head_branch)}", "base": base,
                        "per_page": 100, "page": page})
            if not isinstance(batch, list):
                raise GitHubError("GITHUB_BAD_RESPONSE", "Expected pull request list")
            results.extend(batch)
            if len(batch) < 100:
                return results
        raise GitHubError("GITHUB_BAD_RESPONSE", "Pull request pagination limit exceeded")

    def pull_request(self, number: int) -> dict:
        return self.request("GET", f"/pulls/{int(number)}")

    def create_pull_request(self, *, branch: str, title: str, body: str) -> dict:
        return self.request("POST", "/pulls", json={
            "head": self._ref(branch), "base": "main", "title": title, "body": body,
            "draft": False,
        })

    def close_pull_request(self, number: int) -> dict:
        return self.request("PATCH", f"/pulls/{int(number)}", json={"state": "closed"})

    def merge_pull_request(self, number: int, expected_head_sha: str) -> dict:
        return self.request("PUT", f"/pulls/{int(number)}/merge", json={
            "sha": self._sha(expected_head_sha), "merge_method": "merge",
        })
