import hashlib
import json
from types import SimpleNamespace
import pytest
from backend.app.services.notifier.git_publisher import (
    PublicationSpec, PublicationError, GitPublisher, PublicationResult,
)
from backend.app.infrastructure.github.client import GitHubConfig, GitHubClient, GitHubError
import httpx

D = '550e8400-e29b-41d4-a716-446655440000'
A = '0x' + '11' * 32
P = '0x' + '22' * 20
R = '0x' + '33' * 32
S = '0x' + '44' * 32
T = '0x' + '55' * 32
CANON = b'{"info":{"title":"Example","version":"1"},"openapi":"3.1.0"}'
H = '0x' + hashlib.sha256(CANON).hexdigest()
SHA = 'a' * 40


def baseline():
    return PublicationSpec(deployment_id=D, api_id=A, api_name='orders-api', provider=P,
                           version=1, openapi_hash=H, canonical_bytes=CANON)


def candidate():
    return PublicationSpec(deployment_id=D, api_id=A, api_name='orders-api', provider=P,
                           version=2, openapi_hash=H, canonical_bytes=CANON, proposal_id=12,
                           baseline_version=1, baseline_hash=H, report_hash=R,
                           strategy_id=S, policy_version=1, attestation_digest=T)


def test_canonical_artifact_and_paths():
    b = baseline()
    assert b.files()[f'{b.namespace}/versions/1.json'].endswith(b'\n')
    assert json.loads(b.files()[f'{b.namespace}/metadata.json'])['proposalId'] is None
    assert candidate().branch == f'proposals/{D}/12'


def test_canonical_hash_mismatch_fails_closed():
    with pytest.raises(PublicationError, match='SHA-256'):
        PublicationSpec(deployment_id=D, api_id=A, api_name='orders-api', provider=P,
                        version=1, openapi_hash='0x'+'00'*32, canonical_bytes=CANON)


def test_empty_token_rejected():
    with pytest.raises(ValueError):
        GitHubConfig(owner='org', repo='api-specs', token='')


def test_github_rate_limit_is_not_permissions_error():
    def respond(request):
        return httpx.Response(403, headers={'X-RateLimit-Remaining': '0', 'Retry-After': '4'}, json={'message': 'limit'})
    c = GitHubClient(GitHubConfig('org', 'api-specs', 'token'),
                     http=httpx.Client(transport=httpx.MockTransport(respond), base_url='https://api.github.com'))
    with pytest.raises(GitHubError) as e:
        c.ref('main')
    assert e.value.code == 'GITHUB_RATE_LIMITED' and e.value.retry_after == 4


class FakeChain:
    def get_authorized_release(self, api_id, version):
        return SimpleNamespace(authorized=True, open_api_hash=H)

    def is_release_authorized(self, api_id, version, runtime_hash):
        return True

    def get_proposal(self, proposal_id):
        return SimpleNamespace(exists=True, api_id=A, provider=P, candidate_version=2,
                               open_api_hash=H, baseline_version=1, baseline_hash=H,
                               report_hash=R, strategy_id=S, policy_version=1,
                               attestation_digest=T, state=SimpleNamespace(name='PENDING'))


class FakeGit:
    def __init__(self):
        self.config = SimpleNamespace(full_name='org/api-specs')
        self.main = SHA
        self.files = {}
        self.writes = 0
        self.commit_history = [SHA]

    def ref(self, name):
        return self.main if name == 'main' else None

    def read_file(self, path, sha):
        return self.files.get((sha, path))

    def write_commit(self, *, parent_sha, files, message):
        assert parent_sha == SHA
        self.writes += 1
        for k, v in files.items():
            self.files[('b'*40, k)] = v
        return 'b'*40

    def update_branch(self, branch, sha):
        assert branch == 'main'
        self.main = sha

    def commits_for_path(self, path: str, *, ref: str = "main") -> list[str]:
        return self.commit_history


def test_bootstrap_publishes_and_verifies_three_files():
    git = FakeGit()
    result = GitPublisher(git, FakeChain()).publish_baseline(baseline())
    assert result.status == 'BASELINE_PUBLISHED'
    assert result.commit_sha == 'b'*40
    assert git.writes == 1


def test_bootstrap_reconciles_already_published():
    git = FakeGit()
    b = baseline()
    for path, data in b.files().items():
        git.files[(SHA, path)] = data
    result = GitPublisher(git, FakeChain()).publish_baseline(b)
    assert result.status == 'BASELINE_PUBLISHED'
    assert git.writes == 0


def test_github_compare_endpoint_is_allowed():
    import httpx

    from backend.app.infrastructure.github.client import (
        GitHubClient,
        GitHubConfig,
    )

    base = "a" * 40
    head = "b" * 40

    def handler(request):
        assert request.url.path.endswith(
            f"/compare/{base}...{head}"
        )

        return httpx.Response(
            200,
            json={
                "files": [
                    {"filename": "smoke-tests/test.txt"}
                ]
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="https://api.github.com",
    ) as http:
        client = GitHubClient(
            GitHubConfig(
                owner="example",
                repo="specs",
                token="test-token",
            ),
            http=http,
        )

        changed = client.changed_paths(base, head)

    assert changed == {"smoke-tests/test.txt"}

def test_merge_sha_fallback_verified(monkeypatch):
    git = FakeGit()
    publisher = GitPublisher(git, FakeChain())

    main_sha = "c" * 40
    proposal_sha = "b" * 40

    verified = []

    monkeypatch.setattr(
        git,
        "commit",
        lambda sha: {
            "parents": [{"sha": proposal_sha}]
        },
        raising=False,
    )

    monkeypatch.setattr(
        publisher,
        "_verify_files",
        lambda spec, sha: verified.append(sha),
    )

    result = publisher._resolve_merge_commit(
        candidate(),
        {"merged_at": "2026-12-23T10:35:34Z",
         "merge_commit_sha": None},
        main_sha,
        proposal_sha,
    )

    assert result == main_sha
    assert verified == [main_sha]


def test_merge_sha_fallback_rejects_wrong_parent(monkeypatch):
    git = FakeGit()
    publisher = GitPublisher(git, FakeChain())

    monkeypatch.setattr(
        git,
        "commit",
        lambda sha: {
            "parents": [{"sha": "d" * 40}]
        },
        raising=False,
    )

    with pytest.raises(
        PublicationError,
        match="Cannot verify merge commit ancestry",
    ):
        publisher._resolve_merge_commit(
            candidate(),
            {"merged_at": "2026-12-23T10:35:34Z",
             "merge_commit_sha": None},
            "c" * 40,
            "b" * 40,
        )
