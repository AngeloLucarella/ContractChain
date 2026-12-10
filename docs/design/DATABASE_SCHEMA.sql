-- ContractChain — specifica consolidata D-77–D-91 e D-92–D-106, migrazione iniziale di riferimento.
-- Impostare e verificare PRAGMA foreign_keys=ON prima di BEGIN su ogni connessione.
-- SQLite >= 3.38 con JSON disponibile. WAL/configurazione: vedere DATABASE_SCHEMA.md.
-- Il migration runner esegue tutto in una transazione e registra schema_migrations.

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY CHECK (version > 0),
    name TEXT NOT NULL,
    script_sha256 TEXT NOT NULL CHECK (length(script_sha256) = 66 AND substr(script_sha256,1,2) = '0x' AND substr(script_sha256,3) NOT GLOB '*[^0-9a-f]*'),
    applied_at TEXT NOT NULL
) STRICT;

CREATE TABLE deployment_contexts (
    deployment_id TEXT PRIMARY KEY NOT NULL,
    chain_id TEXT NOT NULL CHECK (length(chain_id) BETWEEN 1 AND 78 AND chain_id NOT GLOB '*[^0-9]*' AND (length(chain_id)=1 OR substr(chain_id,1,1)<>'0') AND (length(chain_id)<78 OR chain_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    governance_address TEXT NOT NULL CHECK (length(governance_address) = 42 AND substr(governance_address,1,2) = '0x' AND substr(governance_address,3) NOT GLOB '*[^0-9a-f]*'),
    registry_address TEXT NOT NULL CHECK (length(registry_address) = 42 AND substr(registry_address,1,2) = '0x' AND substr(registry_address,3) NOT GLOB '*[^0-9a-f]*'),
    governance_deployment_block TEXT NOT NULL CHECK (length(governance_deployment_block) BETWEEN 1 AND 78 AND governance_deployment_block NOT GLOB '*[^0-9]*' AND (length(governance_deployment_block)=1 OR substr(governance_deployment_block,1,1)<>'0') AND (length(governance_deployment_block)<78 OR governance_deployment_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    registry_deployment_block TEXT NOT NULL CHECK (length(registry_deployment_block) BETWEEN 1 AND 78 AND registry_deployment_block NOT GLOB '*[^0-9]*' AND (length(registry_deployment_block)=1 OR substr(registry_deployment_block,1,1)<>'0') AND (length(registry_deployment_block)<78 OR registry_deployment_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    governance_deployment_tx_hash TEXT NOT NULL CHECK (length(governance_deployment_tx_hash) = 66 AND substr(governance_deployment_tx_hash,1,2) = '0x' AND substr(governance_deployment_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registry_deployment_tx_hash TEXT NOT NULL CHECK (length(registry_deployment_tx_hash) = 66 AND substr(registry_deployment_tx_hash,1,2) = '0x' AND substr(registry_deployment_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    governance_deployment_block_hash TEXT NOT NULL CHECK (length(governance_deployment_block_hash) = 66 AND substr(governance_deployment_block_hash,1,2) = '0x' AND substr(governance_deployment_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registry_deployment_block_hash TEXT NOT NULL CHECK (length(registry_deployment_block_hash) = 66 AND substr(registry_deployment_block_hash,1,2) = '0x' AND substr(registry_deployment_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE','SUSPENDED','ARCHIVED')),
    UNIQUE (deployment_id, chain_id),
    CHECK (governance_address <> registry_address)
) STRICT;

CREATE TABLE organizations (
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (length(trim(display_name)) > 0)
) STRICT;

CREATE TABLE api_credentials (
    credential_id TEXT PRIMARY KEY NOT NULL,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    api_key_hash TEXT NOT NULL CHECK (length(api_key_hash) = 66 AND substr(api_key_hash,1,2) = '0x' AND substr(api_key_hash,3) NOT GLOB '*[^0-9a-f]*') UNIQUE,
    is_active INTEGER NOT NULL CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    CHECK ((is_active=1 AND revoked_at IS NULL) OR (is_active=0 AND revoked_at IS NOT NULL))
) STRICT;

CREATE TABLE organization_contacts (
    contact_id TEXT PRIMARY KEY NOT NULL,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    email TEXT NOT NULL,
    is_active INTEGER NOT NULL CHECK (is_active IN (0,1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (length(trim(email)) > 0)
) STRICT;

CREATE TABLE artifacts (
    artifact_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    artifact_type TEXT NOT NULL CHECK (artifact_type IN ('OPENAPI','REPORT')),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 66 AND substr(sha256,1,2) = '0x' AND substr(sha256,3) NOT GLOB '*[^0-9a-f]*'),
    relative_path TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, artifact_id),
    UNIQUE (deployment_id, artifact_type, sha256),
    CHECK (relative_path = deployment_id || '/' || CASE artifact_type WHEN 'OPENAPI' THEN 'openapi' ELSE 'reports' END || '/' || substr(sha256,3) || '.json')
) STRICT;

CREATE TABLE baseline_preparations (
    preparation_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    prepared_by TEXT NOT NULL CHECK (length(prepared_by) = 42 AND substr(prepared_by,1,2) = '0x' AND substr(prepared_by,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    api_name TEXT NOT NULL CHECK (length(api_name) BETWEEN 1 AND 64 AND api_name NOT GLOB '*[^a-z0-9-]*' AND substr(api_name,1,1)<>'-' AND substr(api_name,-1)<>'-' AND instr(api_name,'--')=0),
    baseline_artifact_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, preparation_id),
    FOREIGN KEY (deployment_id, baseline_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE analyses (
    analysis_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    baseline_version TEXT NOT NULL CHECK (length(baseline_version) BETWEEN 1 AND 78 AND baseline_version NOT GLOB '*[^0-9]*' AND (length(baseline_version)=1 OR substr(baseline_version,1,1)<>'0') AND (length(baseline_version)<78 OR baseline_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND baseline_version<>'0'),
    candidate_version TEXT NOT NULL CHECK (length(candidate_version) BETWEEN 1 AND 78 AND candidate_version NOT GLOB '*[^0-9]*' AND (length(candidate_version)=1 OR substr(candidate_version,1,1)<>'0') AND (length(candidate_version)<78 OR candidate_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND candidate_version<>'0'),
    baseline_artifact_id TEXT NOT NULL,
    candidate_artifact_id TEXT NOT NULL,
    report_artifact_id TEXT NOT NULL,
    strategy_id TEXT NOT NULL CHECK (length(strategy_id) = 66 AND substr(strategy_id,1,2) = '0x' AND substr(strategy_id,3) NOT GLOB '*[^0-9a-f]*'),
    strategy_name TEXT NOT NULL,
    policy_version TEXT NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 78 AND policy_version NOT GLOB '*[^0-9]*' AND (length(policy_version)=1 OR substr(policy_version,1,1)<>'0') AND (length(policy_version)<78 OR policy_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND policy_version<>'0'),
    analysis_status TEXT NOT NULL CHECK (analysis_status IN ('COMPATIBLE','REQUIRES_REVIEW')),
    has_breaking INTEGER NOT NULL CHECK (has_breaking IN (0,1)),
    total_changes INTEGER NOT NULL CHECK (total_changes >= 0),
    breaking_changes INTEGER NOT NULL CHECK (breaking_changes >= 0),
    non_breaking_changes INTEGER NOT NULL CHECK (non_breaking_changes >= 0),
    unknown_changes INTEGER NOT NULL CHECK (unknown_changes >= 0),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, analysis_id),
    FOREIGN KEY (deployment_id, baseline_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, candidate_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, report_artifact_id) REFERENCES artifacts(deployment_id, artifact_id) ON DELETE RESTRICT,
    CHECK ((analysis_status='COMPATIBLE' AND has_breaking=0) OR (analysis_status='REQUIRES_REVIEW' AND has_breaking=1)),
    CHECK (total_changes = breaking_changes + non_breaking_changes + unknown_changes),
    CHECK (has_breaking=1 OR (breaking_changes=0 AND unknown_changes=0))
) STRICT;

CREATE TABLE attestations (
    attestation_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    analysis_id TEXT NOT NULL UNIQUE,
    nonce TEXT NOT NULL CHECK (length(nonce) = 66 AND substr(nonce,1,2) = '0x' AND substr(nonce,3) NOT GLOB '*[^0-9a-f]*'),
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    payload_json TEXT NOT NULL CHECK (CASE WHEN payload_json IS NULL THEN 0 WHEN json_valid(payload_json) THEN json_type(payload_json) = 'object' ELSE 0 END),
    domain_json TEXT NOT NULL CHECK (CASE WHEN domain_json IS NULL THEN 0 WHEN json_valid(domain_json) THEN json_type(domain_json) = 'object' ELSE 0 END),
    signature TEXT NOT NULL CHECK (length(signature) = 132 AND substr(signature,1,2) = '0x' AND substr(signature,3) NOT GLOB '*[^0-9a-f]*'),
    notary_signer TEXT NOT NULL CHECK (length(notary_signer) = 42 AND substr(notary_signer,1,2) = '0x' AND substr(notary_signer,3) NOT GLOB '*[^0-9a-f]*'),
    expires_at TEXT NOT NULL CHECK (length(expires_at) BETWEEN 1 AND 78 AND expires_at NOT GLOB '*[^0-9]*' AND (length(expires_at)=1 OR substr(expires_at,1,1)<>'0') AND (length(expires_at)<78 OR expires_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND expires_at<>'0'),
    created_at TEXT NOT NULL,
    UNIQUE (deployment_id, attestation_id, attestation_digest),
    UNIQUE (deployment_id, analysis_id, attestation_id),
    UNIQUE (deployment_id, nonce),
    UNIQUE (deployment_id, attestation_digest),
    FOREIGN KEY (deployment_id, analysis_id) REFERENCES analyses(deployment_id, analysis_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE apis (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    api_name TEXT NOT NULL CHECK (length(api_name) BETWEEN 1 AND 64 AND api_name NOT GLOB '*[^a-z0-9-]*' AND substr(api_name,1,1)<>'-' AND substr(api_name,-1)<>'-' AND instr(api_name,'--')=0),
    latest_approved_version TEXT NOT NULL CHECK (length(latest_approved_version) BETWEEN 1 AND 78 AND latest_approved_version NOT GLOB '*[^0-9]*' AND (length(latest_approved_version)=1 OR substr(latest_approved_version,1,1)<>'0') AND (length(latest_approved_version)<78 OR latest_approved_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND latest_approved_version<>'0'),
    latest_approved_hash TEXT NOT NULL CHECK (length(latest_approved_hash) = 66 AND substr(latest_approved_hash,1,2) = '0x' AND substr(latest_approved_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registration_tx_hash TEXT NOT NULL CHECK (length(registration_tx_hash) = 66 AND substr(registration_tx_hash,1,2) = '0x' AND substr(registration_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registered_at TEXT NOT NULL CHECK (length(registered_at) BETWEEN 1 AND 78 AND registered_at NOT GLOB '*[^0-9]*' AND (length(registered_at)=1 OR substr(registered_at,1,1)<>'0') AND (length(registered_at)<78 OR registered_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, api_id),
    UNIQUE (deployment_id, provider_address, api_name)
) STRICT;

CREATE TABLE consumer_dependencies (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    registration_tx_hash TEXT NOT NULL CHECK (length(registration_tx_hash) = 66 AND substr(registration_tx_hash,1,2) = '0x' AND substr(registration_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    registered_at TEXT NOT NULL CHECK (length(registered_at) BETWEEN 1 AND 78 AND registered_at NOT GLOB '*[^0-9]*' AND (length(registered_at)=1 OR substr(registered_at,1,1)<>'0') AND (length(registered_at)<78 OR registered_at COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, api_id, consumer_address),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE proposals (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    provider_address TEXT NOT NULL CHECK (length(provider_address) = 42 AND substr(provider_address,1,2) = '0x' AND substr(provider_address,3) NOT GLOB '*[^0-9a-f]*'),
    baseline_version TEXT NOT NULL CHECK (length(baseline_version) BETWEEN 1 AND 78 AND baseline_version NOT GLOB '*[^0-9]*' AND (length(baseline_version)=1 OR substr(baseline_version,1,1)<>'0') AND (length(baseline_version)<78 OR baseline_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND baseline_version<>'0'),
    baseline_hash TEXT NOT NULL CHECK (length(baseline_hash) = 66 AND substr(baseline_hash,1,2) = '0x' AND substr(baseline_hash,3) NOT GLOB '*[^0-9a-f]*'),
    candidate_version TEXT NOT NULL CHECK (length(candidate_version) BETWEEN 1 AND 78 AND candidate_version NOT GLOB '*[^0-9]*' AND (length(candidate_version)=1 OR substr(candidate_version,1,1)<>'0') AND (length(candidate_version)<78 OR candidate_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND candidate_version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    report_hash TEXT NOT NULL CHECK (length(report_hash) = 66 AND substr(report_hash,1,2) = '0x' AND substr(report_hash,3) NOT GLOB '*[^0-9a-f]*'),
    strategy_id TEXT NOT NULL CHECK (length(strategy_id) = 66 AND substr(strategy_id,1,2) = '0x' AND substr(strategy_id,3) NOT GLOB '*[^0-9a-f]*'),
    policy_version TEXT NOT NULL CHECK (length(policy_version) BETWEEN 1 AND 78 AND policy_version NOT GLOB '*[^0-9]*' AND (length(policy_version)=1 OR substr(policy_version,1,1)<>'0') AND (length(policy_version)<78 OR policy_version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND policy_version<>'0'),
    has_breaking INTEGER NOT NULL CHECK (has_breaking IN (0,1)),
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    notary_signer TEXT NOT NULL CHECK (length(notary_signer) = 42 AND substr(notary_signer,1,2) = '0x' AND substr(notary_signer,3) NOT GLOB '*[^0-9a-f]*'),
    correlation_error_code TEXT,
    state TEXT NOT NULL CHECK (state IN ('Pending','Approved','Rejected')),
    eligible_consumer_count TEXT NOT NULL CHECK (length(eligible_consumer_count) BETWEEN 1 AND 78 AND eligible_consumer_count NOT GLOB '*[^0-9]*' AND (length(eligible_consumer_count)=1 OR substr(eligible_consumer_count,1,1)<>'0') AND (length(eligible_consumer_count)<78 OR eligible_consumer_count COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    objection_threshold TEXT NOT NULL CHECK (length(objection_threshold) BETWEEN 1 AND 78 AND objection_threshold NOT GLOB '*[^0-9]*' AND (length(objection_threshold)=1 OR substr(objection_threshold,1,1)<>'0') AND (length(objection_threshold)<78 OR objection_threshold COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    objection_count TEXT NOT NULL CHECK (length(objection_count) BETWEEN 1 AND 78 AND objection_count NOT GLOB '*[^0-9]*' AND (length(objection_count)=1 OR substr(objection_count,1,1)<>'0') AND (length(objection_count)<78 OR objection_count COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    created_at_chain TEXT NOT NULL CHECK (length(created_at_chain) BETWEEN 1 AND 78 AND created_at_chain NOT GLOB '*[^0-9]*' AND (length(created_at_chain)=1 OR substr(created_at_chain,1,1)<>'0') AND (length(created_at_chain)<78 OR created_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    deadline TEXT NOT NULL CHECK (length(deadline) BETWEEN 1 AND 78 AND deadline NOT GLOB '*[^0-9]*' AND (length(deadline)=1 OR substr(deadline,1,1)<>'0') AND (length(deadline)<78 OR deadline COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    finalized_at_chain TEXT  CHECK (finalized_at_chain IS NULL OR (length(finalized_at_chain) BETWEEN 1 AND 78 AND finalized_at_chain NOT GLOB '*[^0-9]*' AND (length(finalized_at_chain)=1 OR substr(finalized_at_chain,1,1)<>'0') AND (length(finalized_at_chain)<78 OR finalized_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935'))),
    creation_tx_hash TEXT NOT NULL CHECK (length(creation_tx_hash) = 66 AND substr(creation_tx_hash,1,2) = '0x' AND substr(creation_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    finalization_tx_hash TEXT  CHECK (finalization_tx_hash IS NULL OR (length(finalization_tx_hash) = 66 AND substr(finalization_tx_hash,1,2) = '0x' AND substr(finalization_tx_hash,3) NOT GLOB '*[^0-9a-f]*')),
    PRIMARY KEY (deployment_id, proposal_id),
    UNIQUE (deployment_id, proposal_id, attestation_digest),
    UNIQUE (deployment_id, proposal_id, api_id),
    UNIQUE (deployment_id, proposal_id, api_id, candidate_version, openapi_hash),
    UNIQUE (deployment_id, attestation_digest),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    CHECK ((length(objection_count) < length(eligible_consumer_count) OR (length(objection_count) = length(eligible_consumer_count) AND objection_count COLLATE BINARY <= eligible_consumer_count))),
    CHECK ((state='Pending' AND finalized_at_chain IS NULL AND finalization_tx_hash IS NULL) OR (state IN ('Approved','Rejected') AND finalized_at_chain IS NOT NULL AND finalization_tx_hash IS NOT NULL)),
    CHECK (has_breaking=1 OR (state='Approved' AND deadline='0' AND eligible_consumer_count='0' AND objection_threshold='0' AND objection_count='0' AND created_at_chain=finalized_at_chain AND creation_tx_hash=finalization_tx_hash)),
    CHECK (has_breaking=0 OR deadline<>'0'),
    CHECK ((eligible_consumer_count='0' AND objection_threshold='0') OR (eligible_consumer_count<>'0' AND objection_threshold<>'0'))
) STRICT;

CREATE TABLE authorized_releases (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    version TEXT NOT NULL CHECK (length(version) BETWEEN 1 AND 78 AND version NOT GLOB '*[^0-9]*' AND (length(version)=1 OR substr(version,1,1)<>'0') AND (length(version)<78 OR version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT  CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    authorization_tx_hash TEXT NOT NULL CHECK (length(authorization_tx_hash) = 66 AND substr(authorization_tx_hash,1,2) = '0x' AND substr(authorization_tx_hash,3) NOT GLOB '*[^0-9a-f]*'),
    PRIMARY KEY (deployment_id, api_id, version),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id, version, openapi_hash) REFERENCES proposals(deployment_id, proposal_id, api_id, candidate_version, openapi_hash) ON DELETE RESTRICT,
    CHECK ((version='1' AND proposal_id IS NULL) OR (version<>'1' AND proposal_id IS NOT NULL))
) STRICT;

CREATE TABLE objections (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_hash TEXT NOT NULL CHECK (length(transaction_hash) = 66 AND substr(transaction_hash,1,2) = '0x' AND substr(transaction_hash,3) NOT GLOB '*[^0-9a-f]*'),
    block_number TEXT NOT NULL CHECK (length(block_number) BETWEEN 1 AND 78 AND block_number NOT GLOB '*[^0-9]*' AND (length(block_number)=1 OR substr(block_number,1,1)<>'0') AND (length(block_number)<78 OR block_number COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    transaction_index INTEGER NOT NULL CHECK (transaction_index >= 0),
    log_index INTEGER NOT NULL CHECK (log_index >= 0),
    submitted_at_chain TEXT NOT NULL CHECK (length(submitted_at_chain) BETWEEN 1 AND 78 AND submitted_at_chain NOT GLOB '*[^0-9]*' AND (length(submitted_at_chain)=1 OR substr(submitted_at_chain,1,1)<>'0') AND (length(submitted_at_chain)<78 OR submitted_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    PRIMARY KEY (deployment_id, proposal_id, consumer_address),
    FOREIGN KEY (deployment_id, proposal_id) REFERENCES proposals(deployment_id, proposal_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE proposal_attestations (
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    attestation_id TEXT NOT NULL UNIQUE,
    attestation_digest TEXT NOT NULL CHECK (length(attestation_digest) = 66 AND substr(attestation_digest,1,2) = '0x' AND substr(attestation_digest,3) NOT GLOB '*[^0-9a-f]*'),
    linked_at TEXT NOT NULL,
    PRIMARY KEY (deployment_id, proposal_id),
    FOREIGN KEY (deployment_id, proposal_id, attestation_digest) REFERENCES proposals(deployment_id, proposal_id, attestation_digest) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, attestation_id, attestation_digest) REFERENCES attestations(deployment_id, attestation_id, attestation_digest) ON DELETE RESTRICT
) STRICT;

CREATE TABLE blockchain_events (
    event_id INTEGER PRIMARY KEY,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    chain_id TEXT NOT NULL CHECK (length(chain_id) BETWEEN 1 AND 78 AND chain_id NOT GLOB '*[^0-9]*' AND (length(chain_id)=1 OR substr(chain_id,1,1)<>'0') AND (length(chain_id)<78 OR chain_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    contract_address TEXT NOT NULL CHECK (length(contract_address) = 42 AND substr(contract_address,1,2) = '0x' AND substr(contract_address,3) NOT GLOB '*[^0-9a-f]*'),
    block_number TEXT NOT NULL CHECK (length(block_number) BETWEEN 1 AND 78 AND block_number NOT GLOB '*[^0-9]*' AND (length(block_number)=1 OR substr(block_number,1,1)<>'0') AND (length(block_number)<78 OR block_number COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    block_hash TEXT NOT NULL CHECK (length(block_hash) = 66 AND substr(block_hash,1,2) = '0x' AND substr(block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_hash TEXT NOT NULL CHECK (length(transaction_hash) = 66 AND substr(transaction_hash,1,2) = '0x' AND substr(transaction_hash,3) NOT GLOB '*[^0-9a-f]*'),
    transaction_index INTEGER NOT NULL CHECK (transaction_index >= 0),
    log_index INTEGER NOT NULL CHECK (log_index >= 0),
    event_name TEXT NOT NULL,
    event_payload TEXT NOT NULL CHECK (CASE WHEN event_payload IS NULL THEN 0 WHEN json_valid(event_payload) THEN json_type(event_payload) = 'object' ELSE 0 END),
    processed_at TEXT NOT NULL,
    UNIQUE (deployment_id, event_id),
    UNIQUE (deployment_id, contract_address, block_hash, log_index),
    FOREIGN KEY (deployment_id, chain_id) REFERENCES deployment_contexts(deployment_id, chain_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE event_checkpoints (
    deployment_id TEXT PRIMARY KEY NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    last_processed_block TEXT NOT NULL CHECK (length(last_processed_block) BETWEEN 1 AND 78 AND last_processed_block NOT GLOB '*[^0-9]*' AND (length(last_processed_block)=1 OR substr(last_processed_block,1,1)<>'0') AND (length(last_processed_block)<78 OR last_processed_block COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935')),
    last_processed_block_hash TEXT NOT NULL CHECK (length(last_processed_block_hash) = 66 AND substr(last_processed_block_hash,1,2) = '0x' AND substr(last_processed_block_hash,3) NOT GLOB '*[^0-9a-f]*'),
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE idempotency_requests (
    request_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    wallet_address TEXT NOT NULL CHECK (length(wallet_address) = 42 AND substr(wallet_address,1,2) = '0x' AND substr(wallet_address,3) NOT GLOB '*[^0-9a-f]*') REFERENCES organizations(wallet_address) ON DELETE RESTRICT,
    operation_scope TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_fingerprint TEXT NOT NULL CHECK (length(request_fingerprint) = 66 AND substr(request_fingerprint,1,2) = '0x' AND substr(request_fingerprint,3) NOT GLOB '*[^0-9a-f]*'),
    status TEXT NOT NULL CHECK (status IN ('IN_PROGRESS','COMPLETED','FAILED')),
    attempt_token TEXT NOT NULL,
    preparation_id TEXT UNIQUE,
    analysis_id TEXT UNIQUE,
    attestation_id TEXT UNIQUE,
    http_status INTEGER CHECK (http_status BETWEEN 100 AND 599),
    response_json TEXT CHECK (CASE WHEN response_json IS NULL THEN 1 WHEN json_valid(response_json) THEN json_type(response_json) = 'object' ELSE 0 END),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, wallet_address, operation_scope, idempotency_key),
    FOREIGN KEY (deployment_id, preparation_id) REFERENCES baseline_preparations(deployment_id, preparation_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, analysis_id, attestation_id) REFERENCES attestations(deployment_id, analysis_id, attestation_id) ON DELETE RESTRICT,
    CHECK ((status='COMPLETED' AND http_status IS NOT NULL AND http_status=201 AND response_json IS NOT NULL AND ((operation_scope='POST /api/v1/baselines/prepare' AND preparation_id IS NOT NULL AND analysis_id IS NULL AND attestation_id IS NULL) OR (operation_scope GLOB 'POST /api/v1/apis/*/analyses' AND preparation_id IS NULL AND analysis_id IS NOT NULL AND attestation_id IS NOT NULL))) OR (status IN ('IN_PROGRESS','FAILED') AND preparation_id IS NULL AND analysis_id IS NULL AND attestation_id IS NULL AND (status<>'IN_PROGRESS' OR (http_status IS NULL AND response_json IS NULL))))
) STRICT;

CREATE TABLE outbox_tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    source_event_id INTEGER NOT NULL CHECK (source_event_id >= 0),
    task_type TEXT NOT NULL CHECK (task_type IN ('PUBLISH_BASELINE','PUBLISH_PROPOSAL','OPENING_NOTIFICATION','REMINDER_NOTIFICATION','SYNC_FINALIZATION')),
    status TEXT NOT NULL CHECK (status IN ('PENDING','PROCESSING','RETRY_WAIT','COMPLETED','FAILED','CANCELLED')),
    scheduled_at_chain TEXT CHECK (scheduled_at_chain IS NULL OR (length(scheduled_at_chain) BETWEEN 1 AND 78 AND scheduled_at_chain NOT GLOB '*[^0-9]*' AND (length(scheduled_at_chain)=1 OR substr(scheduled_at_chain,1,1)<>'0') AND (length(scheduled_at_chain)<78 OR scheduled_at_chain COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935'))),
    attempt_count INTEGER NOT NULL CHECK (attempt_count >= 0) DEFAULT 0,
    next_attempt_at TEXT,
    last_error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, proposal_id, task_type),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id) REFERENCES proposals(deployment_id, proposal_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, source_event_id) REFERENCES blockchain_events(deployment_id, event_id) ON DELETE RESTRICT,
    CHECK ((task_type='PUBLISH_BASELINE' AND proposal_id IS NULL) OR (task_type<>'PUBLISH_BASELINE' AND proposal_id IS NOT NULL)),
    CHECK ((task_type='REMINDER_NOTIFICATION' AND scheduled_at_chain IS NOT NULL) OR (task_type<>'REMINDER_NOTIFICATION' AND scheduled_at_chain IS NULL)),
    CHECK (status<>'CANCELLED' OR task_type IN ('OPENING_NOTIFICATION','REMINDER_NOTIFICATION')),
    CHECK (status<>'RETRY_WAIT' OR next_attempt_at IS NOT NULL)
) STRICT;

CREATE TABLE git_publications (
    publication_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    api_id TEXT NOT NULL CHECK (length(api_id) = 66 AND substr(api_id,1,2) = '0x' AND substr(api_id,3) NOT GLOB '*[^0-9a-f]*'),
    version TEXT NOT NULL CHECK (length(version) BETWEEN 1 AND 78 AND version NOT GLOB '*[^0-9]*' AND (length(version)=1 OR substr(version,1,1)<>'0') AND (length(version)<78 OR version COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND version<>'0'),
    openapi_hash TEXT NOT NULL CHECK (length(openapi_hash) = 66 AND substr(openapi_hash,1,2) = '0x' AND substr(openapi_hash,3) NOT GLOB '*[^0-9a-f]*'),
    proposal_id TEXT CHECK (proposal_id IS NULL OR (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0')),
    analysis_id TEXT,
    repository TEXT NOT NULL CHECK (length(trim(repository))>0),
    branch_name TEXT,
    base_commit_sha TEXT,
    commit_sha TEXT,
    merge_commit_sha TEXT,
    pull_request_number INTEGER CHECK (pull_request_number > 0),
    pull_request_url TEXT,
    status TEXT NOT NULL CHECK (status IN ('PENDING','BRANCH_CREATED','COMMITTED','PR_OPEN','MERGED','CLOSED','BASELINE_PUBLISHED','FAILED')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (deployment_id, proposal_id),
    UNIQUE (repository, pull_request_number),
    FOREIGN KEY (deployment_id, api_id) REFERENCES apis(deployment_id, api_id) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, proposal_id, api_id, version, openapi_hash) REFERENCES proposals(deployment_id, proposal_id, api_id, candidate_version, openapi_hash) ON DELETE RESTRICT,
    FOREIGN KEY (deployment_id, analysis_id) REFERENCES analyses(deployment_id, analysis_id) ON DELETE RESTRICT,
    CHECK ((proposal_id IS NULL AND version='1' AND analysis_id IS NULL AND pull_request_number IS NULL AND merge_commit_sha IS NULL AND status IN ('PENDING','BASELINE_PUBLISHED','FAILED')) OR (proposal_id IS NOT NULL AND version<>'1' AND status<>'BASELINE_PUBLISHED')),
    CHECK ((pull_request_number IS NULL)=(pull_request_url IS NULL)),
    CHECK (status NOT IN ('BRANCH_CREATED','COMMITTED','PR_OPEN','MERGED','CLOSED') OR (branch_name IS NOT NULL AND base_commit_sha IS NOT NULL AND analysis_id IS NOT NULL)),
    CHECK (status NOT IN ('COMMITTED','PR_OPEN','MERGED','CLOSED','BASELINE_PUBLISHED') OR commit_sha IS NOT NULL),
    CHECK (status NOT IN ('PR_OPEN','MERGED','CLOSED') OR pull_request_number IS NOT NULL),
    CHECK (status<>'MERGED' OR merge_commit_sha IS NOT NULL)
) STRICT;

CREATE TABLE notifications (
    notification_id TEXT PRIMARY KEY NOT NULL,
    deployment_id TEXT NOT NULL REFERENCES deployment_contexts(deployment_id) ON DELETE RESTRICT,
    proposal_id TEXT NOT NULL CHECK (length(proposal_id) BETWEEN 1 AND 78 AND proposal_id NOT GLOB '*[^0-9]*' AND (length(proposal_id)=1 OR substr(proposal_id,1,1)<>'0') AND (length(proposal_id)<78 OR proposal_id COLLATE BINARY <= '115792089237316195423570985008687907853269984665640564039457584007913129639935') AND proposal_id<>'0'),
    consumer_address TEXT NOT NULL CHECK (length(consumer_address) = 42 AND substr(consumer_address,1,2) = '0x' AND substr(consumer_address,3) NOT GLOB '*[^0-9a-f]*'),
    recipient_email TEXT,
    notification_type TEXT NOT NULL CHECK (notification_type IN ('OPENING_NOTIFICATION','REMINDER_NOTIFICATION')),
    status TEXT NOT NULL CHECK (status IN ('PENDING','WAITING_CONTACT','WAITING_PUBLICATION','PROCESSING','RETRY_WAIT','SENT','FAILED','CANCELLED')),
    attempt_count INTEGER NOT NULL CHECK (attempt_count >= 0) DEFAULT 0,
    next_attempt_at TEXT,
    last_error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT,
    UNIQUE (deployment_id, proposal_id, consumer_address, notification_type),
    FOREIGN KEY (deployment_id, proposal_id) REFERENCES proposals(deployment_id, proposal_id) ON DELETE RESTRICT,
    CHECK ((status='SENT' AND sent_at IS NOT NULL AND recipient_email IS NOT NULL) OR (status<>'SENT' AND sent_at IS NULL)),
    CHECK (status NOT IN ('PROCESSING','RETRY_WAIT','SENT') OR recipient_email IS NOT NULL),
    CHECK (status<>'RETRY_WAIT' OR next_attempt_at IS NOT NULL),
    CHECK (status NOT IN ('FAILED','CANCELLED') OR (last_error_code IS NOT NULL AND length(trim(last_error_code))>0)),
    CHECK (status<>'WAITING_PUBLICATION' OR notification_type='OPENING_NOTIFICATION')
) STRICT;

-- Un solo contesto non archiviato, anche quando sospeso.
CREATE UNIQUE INDEX ux_deployment_live ON deployment_contexts((1)) WHERE status <> 'ARCHIVED';
CREATE UNIQUE INDEX ux_contact_active ON organization_contacts(wallet_address) WHERE is_active=1;
CREATE UNIQUE INDEX ux_proposal_pending ON proposals(deployment_id, api_id) WHERE state='Pending';
CREATE INDEX ix_credentials_wallet ON api_credentials(wallet_address);
CREATE INDEX ix_contacts_wallet ON organization_contacts(wallet_address);
CREATE INDEX ix_preparations_api ON baseline_preparations(deployment_id, api_id, created_at, preparation_id);
CREATE INDEX ix_analyses_api ON analyses(deployment_id, api_id, created_at, analysis_id);
CREATE INDEX ix_analyses_baseline ON analyses(deployment_id, baseline_artifact_id);
CREATE INDEX ix_analyses_candidate ON analyses(deployment_id, candidate_artifact_id);
CREATE INDEX ix_analyses_report ON analyses(deployment_id, report_artifact_id);
CREATE INDEX ix_preparations_artifact ON baseline_preparations(deployment_id, baseline_artifact_id);
CREATE INDEX ix_apis_provider ON apis(deployment_id, provider_address, api_id);
CREATE INDEX ix_dependencies_consumer ON consumer_dependencies(deployment_id, consumer_address, api_id);
CREATE INDEX ix_proposals_api_order ON proposals(deployment_id, api_id, length(proposal_id) DESC, proposal_id COLLATE BINARY DESC);
CREATE INDEX ix_proposals_api_state ON proposals(deployment_id, api_id, state, length(proposal_id) DESC, proposal_id COLLATE BINARY DESC);
CREATE INDEX ix_releases_version ON authorized_releases(deployment_id, api_id, length(version) DESC, version COLLATE BINARY DESC);
CREATE INDEX ix_releases_proposal ON authorized_releases(deployment_id, proposal_id);
CREATE INDEX ix_objections_order ON objections(deployment_id, proposal_id, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_events_order ON blockchain_events(deployment_id, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_events_kind ON blockchain_events(deployment_id, event_name, length(block_number), block_number COLLATE BINARY, transaction_index, log_index);
CREATE INDEX ix_idempotency_recovery ON idempotency_requests(deployment_id, status, updated_at);
CREATE INDEX ix_outbox_due ON outbox_tasks(deployment_id, status, next_attempt_at, task_id);
CREATE INDEX ix_outbox_event ON outbox_tasks(deployment_id, source_event_id);
CREATE UNIQUE INDEX ux_outbox_baseline ON outbox_tasks(deployment_id, api_id, task_type) WHERE proposal_id IS NULL;
CREATE UNIQUE INDEX ux_git_baseline ON git_publications(deployment_id, api_id, version) WHERE proposal_id IS NULL;
CREATE INDEX ix_outbox_api ON outbox_tasks(deployment_id, api_id, task_type, status);
CREATE INDEX ix_git_api_version ON git_publications(deployment_id, api_id, length(version), version COLLATE BINARY);
CREATE INDEX ix_git_analysis ON git_publications(deployment_id, analysis_id);
CREATE INDEX ix_notifications_due ON notifications(deployment_id, status, next_attempt_at, notification_id);
CREATE INDEX ix_notifications_scope ON notifications(deployment_id, proposal_id, notification_type, status);
