import json
from fastapi import APIRouter, Depends, HTTPException, Query
from .dependencies import (
    AuthenticatedIdentity,
    RestRuntime,
    api_error,
    authorize_api,
    authorize_proposal,
    get_identity,
    get_runtime,
    has_admin_role,
)
from ..schemas.rest import (
    ApiResponse,
    CompatibilityPolicyResponse,
    ConsumerResponse,
    NotaryConfigurationResponse,
    NotificationStatusResponse,
    PaginatedResponse,
    ProposalResponse,
    PublicationResponse,
    ObjectionResponse,
    ReleaseResponse,
    bytes32_hex,
    positive_uint256_string,
)
from ..infrastructure.persistence import (
    BlockchainEventRepository,
    DeploymentRepository,
)


router = APIRouter(prefix="/api/v1")
ZERO_ADDRESS = "0x" + "00" * 20


def _chain(operation):
    try:
        return operation()
    except HTTPException:
        raise
    except Exception as exc:
        raise api_error(
            503, "BLOCKCHAIN_UNAVAILABLE",
            "Authoritative blockchain read failed.",
        ) from exc


def _id(value):
    try:
        return bytes32_hex(value)
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid API identifier."
        ) from exc


def _proposal_id(value):
    try:
        return int(positive_uint256_string(value))
    except ValueError as exc:
        raise api_error(
            422, "VALIDATION_ERROR", "Invalid proposal identifier."
        ) from exc


def _page(items, offset, limit, sync=None):
    return {
        "items": items[offset:offset + limit],
        "pagination": {
            "offset": offset,
            "limit": limit,
            "total": len(items),
        },
        "sync": sync,
    }


def _api_model(api):
    if isinstance(api, dict):
        return {
            "apiId": api["api_id"],
            "provider": api["provider_address"],
            "apiName": api["api_name"],
            "latestApprovedVersion": api["latest_approved_version"],
            "latestApprovedHash": api["latest_approved_hash"],
            "pendingProposalId": api["pending_proposal_id"],
        }

    return {
        "apiId": api.api_id,
        "provider": api.provider.lower(),
        "apiName": api.api_name,
        "latestApprovedVersion": str(api.latest_approved_version),
        "latestApprovedHash": api.latest_approved_hash.lower(),
        "pendingProposalId": str(api.pending_proposal_id),
    }


def _proposal_model(p):
    if isinstance(p, dict):
        get = p.__getitem__
        state = get("state")
        finalized = get("finalized_at_chain") or "0"
        return {
            "proposalId": get("proposal_id"),
            "apiId": get("api_id"),
            "provider": get("provider_address"),
            "baselineVersion": get("baseline_version"),
            "candidateVersion": get("candidate_version"),
            "baselineHash": get("baseline_hash"),
            "openApiHash": get("openapi_hash"),
            "reportHash": get("report_hash"),
            "hasBreaking": bool(get("has_breaking")),
            "strategyId": get("strategy_id"),
            "policyVersion": get("policy_version"),
            "attestationDigest": get("attestation_digest"),
            "notarySigner": get("notary_signer"),
            "state": state,
            "createdAt": get("created_at_chain"),
            "deadline": get("deadline"),
            "finalizedAt": finalized,
            "eligibleConsumerCount": get("eligible_consumer_count"),
            "objectionThreshold": get("objection_threshold"),
            "objectionCount": get("objection_count"),
        }

    states = {0: "Pending", 1: "Approved", 2: "Rejected"}
    return {
        "proposalId": str(p.proposal_id),
        "apiId": p.api_id.lower(),
        "provider": p.provider.lower(),
        "baselineVersion": str(p.baseline_version),
        "candidateVersion": str(p.candidate_version),
        "baselineHash": p.baseline_hash.lower(),
        "openApiHash": p.open_api_hash.lower(),
        "reportHash": p.report_hash.lower(),
        "hasBreaking": p.has_breaking,
        "strategyId": p.strategy_id.lower(),
        "policyVersion": str(p.policy_version),
        "attestationDigest": p.attestation_digest.lower(),
        "notarySigner": p.notary_signer.lower(),
        "state": states[int(p.state)],
        "createdAt": str(p.created_at),
        "deadline": str(p.deadline),
        "finalizedAt": str(p.finalized_at),
        "eligibleConsumerCount": str(p.eligible_consumer_count),
        "objectionThreshold": str(p.objection_threshold),
        "objectionCount": str(p.objection_count),
    }


def _projected(runtime, reader):
    with runtime.database.transaction(immediate=False) as connection:
        context = DeploymentRepository(connection).require_active()

        if context["deployment_id"] != runtime.deployment_id:
            raise api_error(
                503, "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Deployment context mismatch.",
            )

        checkpoint = BlockchainEventRepository(
            connection
        ).checkpoint(runtime.deployment_id)

        rows = reader(connection)

    head = _chain(runtime.blockchain.get_latest_block)

    if checkpoint is None:
        sync = {
            "lastProcessedBlock": None,
            "latestObservedBlock": str(head.number),
            "synchronized": False,
        }
    else:
        height = int(checkpoint["last_processed_block"])

        if height > head.number:
            raise api_error(
                503, "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Checkpoint is ahead of the blockchain.",
            )

        block = _chain(
            lambda: runtime.blockchain.get_block_by_number(
                height
            )
        )

        if block.block_hash.lower() != (
            checkpoint["last_processed_block_hash"].lower()
        ):
            raise api_error(
                503, "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Checkpoint block hash mismatch.",
            )

        sync = {
            "lastProcessedBlock": str(height),
            "latestObservedBlock": str(head.number),
            "synchronized": height == head.number,
        }

    return rows, sync


def _proposal_rows(connection, deployment_id, api_id):
    return [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM proposals "
            "WHERE deployment_id=? AND api_id=?",
            (deployment_id, api_id),
        )
    ]


def _proposal_access(runtime, identity, proposal_id):
    return authorize_proposal(runtime, identity, str(proposal_id))


def _api_access(runtime, identity, api_id):
    return authorize_api(runtime, identity, api_id)


@router.get(
    "/apis",
    response_model=PaginatedResponse[ApiResponse],
    tags=["Governance"],
)
def list_apis(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    def read(connection):
        rows = [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM apis WHERE deployment_id=? "
                "ORDER BY api_id",
                (runtime.deployment_id,),
            )
        ]
        pending = {
            row["api_id"]: row["proposal_id"]
            for row in connection.execute(
                "SELECT api_id,proposal_id FROM proposals "
                "WHERE deployment_id=? AND state='Pending'",
                (runtime.deployment_id,),
            )
        }
        for row in rows:
            row["pending_proposal_id"] = pending.get(
                row["api_id"], "0"
            )
        return rows

    rows, sync = _projected(runtime, read)
    admin = has_admin_role(runtime, identity, "governance")

    permitted = []

    
    for row in rows:
        current = _chain(
            lambda r=row: runtime.blockchain.get_api(r["api_id"])
        )

        if not current.exists:
            continue

        owner = current.provider.lower() == identity.wallet_address

        if admin or owner:
            permitted.append(_api_model(row))
            continue

        consumer = _chain(
            lambda r=row: runtime.blockchain.is_consumer(
                r["api_id"],
                identity.wallet_address,
            )
        )

        if consumer:
            permitted.append(_api_model(row))

    return _page(permitted, offset, limit, sync)


@router.get(
    "/apis/{api_id}",
    response_model=ApiResponse,
    tags=["Governance"],
)
def get_api_details(
    api_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api = _api_access(runtime, identity, _id(api_id))
    return _api_model(api)


@router.get(
    "/apis/{api_id}/consumers",
    response_model=PaginatedResponse[ConsumerResponse],
    tags=["Governance"],
)
def list_api_consumers(
    api_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api_id = _id(api_id)
    _api_access(runtime, identity, api_id)

    consumers = _chain(
        lambda: runtime.blockchain.get_consumers(api_id)
    )

    items = [
        {"consumer": address.lower()}
        for address in sorted(
            consumers, key=lambda a: a.lower()
        )
    ]
    return _page(items, offset, limit)


@router.get(
    "/apis/{api_id}/proposals",
    response_model=PaginatedResponse[ProposalResponse],
    tags=["Governance"],
)
def list_api_proposals(
    api_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api_id = _id(api_id)
    _api_access(runtime, identity, api_id)

    rows, sync = _projected(
        runtime,
        lambda c: _proposal_rows(
            c, runtime.deployment_id, api_id
        ),
    )
    rows.sort(key=lambda r: int(r["proposal_id"]), reverse=True)
    return _page(
        [_proposal_model(row) for row in rows],
        offset, limit, sync,
    )


@router.get(
    "/apis/{api_id}/releases",
    response_model=PaginatedResponse[ReleaseResponse],
    tags=["Governance"],
)
def list_api_releases(
    api_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    api_id = _id(api_id)
    _api_access(runtime, identity, api_id)

    rows, sync = _projected(
        runtime,
        lambda c: [
            dict(r)
            for r in c.execute(
                "SELECT api_id,version,openapi_hash "
                "FROM authorized_releases "
                "WHERE deployment_id=? AND api_id=?",
                (runtime.deployment_id, api_id),
            )
        ],
    )

    rows.sort(key=lambda r: int(r["version"]), reverse=True)
    items = [
        {
            "apiId": row["api_id"],
            "version": row["version"],
            "openApiHash": row["openapi_hash"],
        }
        for row in rows
    ]
    return _page(items, offset, limit, sync)


@router.get(
    "/proposals/{proposal_id}",
    response_model=ProposalResponse,
    tags=["Governance"],
)
def get_proposal_details(
    proposal_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = _proposal_id(proposal_id)
    proposal = _proposal_access(
        runtime, identity, proposal_id
    )
    return _proposal_model(proposal)


@router.get(
    "/proposals/{proposal_id}/consumers",
    response_model=PaginatedResponse[ConsumerResponse],
    tags=["Governance"],
)
def list_proposal_consumers(
    proposal_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = _proposal_id(proposal_id)
    _proposal_access(runtime, identity, proposal_id)

    consumers = _chain(
        lambda: runtime.blockchain.get_proposal_consumers(
            proposal_id
        )
    )

    items = [
        {"consumer": address.lower()}
        for address in sorted(
            consumers, key=lambda a: a.lower()
        )
    ]

    return _page(items, offset, limit)


@router.get(
    "/governance/policy",
    response_model=CompatibilityPolicyResponse,
    tags=["Governance"],
)
def get_policy(
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    policy = _chain(
        runtime.blockchain.get_compatibility_policy
    )
    return {
        "strategyId": policy.strategy_id.lower(),
        "policyVersion": str(policy.policy_version),
    }


@router.get(
    "/governance/notaries",
    response_model=NotaryConfigurationResponse,
    tags=["Governance"],
)
def get_notaries(
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    config = _chain(runtime.blockchain.get_notary_config)

    active = config.active_notary.lower()

    return {
        "activeNotary": (
            None if active == ZERO_ADDRESS else active
        ),
        "standbyNotaries": sorted(
            [x.lower() for x in config.standby_notaries]
        ),
    }


@router.get(
    "/proposals/{proposal_id}/objections",
    response_model=PaginatedResponse[ObjectionResponse],
    tags=["Governance"],
)
def list_proposal_objections(
    proposal_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = _proposal_id(proposal_id)
    _proposal_access(runtime, identity, proposal_id)

    def read(connection):
        return [
            dict(row)
            for row in connection.execute(
                """
                SELECT o.*, e.event_payload
                FROM objections AS o
                LEFT JOIN blockchain_events AS e
                  ON e.deployment_id=o.deployment_id
                 AND e.event_name='ObjectionSubmitted'
                 AND e.transaction_hash=o.transaction_hash
                 AND e.block_number=o.block_number
                 AND e.log_index=o.log_index
                WHERE o.deployment_id=?
                  AND o.proposal_id=?
                """,
                (runtime.deployment_id, str(proposal_id)),
            )
        ]

    rows, sync = _projected(runtime, read)

    rows.sort(
        key=lambda r: (
            int(r["block_number"]),
            r["transaction_index"],
            r["log_index"],
        )
    )

    items = []

    for row in rows:
        if row["event_payload"] is None:
            raise api_error(
                503,
                "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Historical objection event is unavailable.",
            )

        payload = json.loads(row["event_payload"])

        # Event handler and REST must agree on the decoded
        # ObjectionSubmitted event payload.
        count = payload.get("objectionCount")

        if type(count) is not int or count < 0:
            raise api_error(
                503,
                "BLOCKCHAIN_CONTEXT_UNAVAILABLE",
                "Historical objection count is unavailable.",
            )

        items.append({
            "proposalId": row["proposal_id"],
            "consumer": row["consumer_address"],
            "objectionCount": str(count),
            "blockNumber": row["block_number"],
            "transactionHash": row["transaction_hash"],
            "logIndex": str(row["log_index"]),
        })

    return _page(items, offset, limit, sync)


@router.get(
    "/proposals/{proposal_id}/publication",
    response_model=PublicationResponse,
    tags=["Publications"],
)
def get_publication(
    proposal_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = _proposal_id(proposal_id)
    _proposal_access(runtime, identity, proposal_id)

    with runtime.database.connection() as connection:
        row = connection.execute(
            """
            SELECT status, commit_sha, pull_request_url
            FROM git_publications
            WHERE deployment_id=? AND proposal_id=?
            """,
            (runtime.deployment_id, str(proposal_id)),
        ).fetchone()

    if row is None:
        return {
            "proposalId": str(proposal_id),
            "status": "UNAVAILABLE",
            "commitSha": None,
            "pullRequestUrl": None,
        }

    mapping = {
        "PENDING": "PENDING",
        "BRANCH_CREATED": "PENDING",
        "COMMITTED": "PENDING",
        "PR_OPEN": "PUBLISHED",
        "MERGED": "PUBLISHED",
        "CLOSED": "PUBLISHED",
        "FAILED": "FAILED",
    }

    return {
        "proposalId": str(proposal_id),
        "status": mapping[row["status"]],
        "commitSha": row["commit_sha"],
        "pullRequestUrl": row["pull_request_url"],
    }


def _empty_counts(available):
    value = 0 if available else None
    return {
        "total": value,
        "sent": value,
        "pending": value,
        "failed": value,
        "cancelled": value,
    }


def _notification_counts(rows):
    counts = _empty_counts(True)

    mapping = {
        "PENDING": "pending",
        "WAITING_CONTACT": "pending",
        "WAITING_PUBLICATION": "pending",
        "PROCESSING": "pending",
        "RETRY_WAIT": "failed",
        "FAILED": "failed",
        "SENT": "sent",
        "CANCELLED": "cancelled",
    }

    for row in rows:
        category = mapping[row["status"]]
        counts[category] += 1
        counts["total"] += 1

    return counts


@router.get(
    "/proposals/{proposal_id}/notifications",
    response_model=NotificationStatusResponse,
    tags=["Notifications"],
)
def get_notifications(
    proposal_id: str,
    identity: AuthenticatedIdentity = Depends(get_identity),
    runtime: RestRuntime = Depends(get_runtime),
):
    proposal_id = _proposal_id(proposal_id)
    proposal = _proposal_access(
        runtime, identity, proposal_id
    )

    admin = has_admin_role(
        runtime, identity, "governance"
    )

    all_scope = (
        admin
        or proposal.provider.lower() == identity.wallet_address
    )

    scope = "ALL" if all_scope else "SELF"

    with runtime.database.transaction(immediate=False) as connection:
        projected = connection.execute(
            """
            SELECT *
            FROM proposals
            WHERE deployment_id=? AND proposal_id=?
            """,
            (runtime.deployment_id, str(proposal_id)),
        ).fetchone()

        if projected is None:
            rows = []
        else:
            sql = (
                "SELECT notification_type,status "
                "FROM notifications "
                "WHERE deployment_id=? AND proposal_id=?"
            )
            args = [
                runtime.deployment_id,
                str(proposal_id),
            ]

            if scope == "SELF":
                sql += " AND consumer_address=?"
                args.append(identity.wallet_address)

            rows = [
                dict(row)
                for row in connection.execute(sql, args)
            ]

    if projected is None:
        status = "UNAVAILABLE"
        available = False
    elif (
        proposal.eligible_consumer_count == 0
        or not proposal.has_breaking
        or (
            scope == "SELF"
            and not _chain(
                lambda: runtime.blockchain.is_eligible_consumer(
                    proposal_id, identity.wallet_address
                )
            )
        )
    ):
        status = "NOT_APPLICABLE"
        available = True
        rows = []
    else:
        status = "TRACKED"
        available = True

    if status == "UNAVAILABLE":
        opening = _empty_counts(False)
        reminder = _empty_counts(False)
        aggregate = _empty_counts(False)

    elif status == "NOT_APPLICABLE":
        opening = _empty_counts(True)
        reminder = _empty_counts(True)
        aggregate = _empty_counts(True)

    else:
        opening = _notification_counts([
            row for row in rows
            if row["notification_type"] == "OPENING_NOTIFICATION"
        ])

        reminder = _notification_counts([
            row for row in rows
            if row["notification_type"] == "REMINDER_NOTIFICATION"
        ])

        aggregate = {
            key: opening[key] + reminder[key]
            for key in opening
        }

    return {
        "proposalId": str(proposal_id),
        "scope": scope,
        "status": status,
        **aggregate,
        "byType": {
            "opening": opening,
            "reminder": reminder,
        },
    }
