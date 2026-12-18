// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {EIP712} from "@openzeppelin/contracts/utils/cryptography/EIP712.sol";
import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";
import {EnumerableSet} from "@openzeppelin/contracts/utils/structs/EnumerableSet.sol";
import {IAPIGovernance} from "./interfaces/IAPIGovernance.sol";
import {IConsumerDependencyRegistry} from "./interfaces/IConsumerDependencyRegistry.sol";

contract APIGovernance is IAPIGovernance, AccessControl, EIP712 {
    using EnumerableSet for EnumerableSet.AddressSet;

    uint256 public constant MAX_STANDBY_NOTARIES = 2;
    uint256 public constant MAX_API_NAME_LENGTH = 64;

    bytes32 private constant _ATTESTATION_TYPEHASH =
        keccak256(
            "Attestation(bytes32 apiId,address provider,uint256 baselineVersion,bytes32 baselineHash,uint256 candidateVersion,bytes32 openApiHash,bytes32 reportHash,bool hasBreaking,bytes32 strategyId,uint256 policyVersion,bytes32 nonce,uint256 expiresAt)"
        );

    struct Api {
        bool exists;
        address provider;
        string apiName;
        uint256 latestApprovedVersion;
        bytes32 latestApprovedHash;
        uint256 pendingProposalId;
    }

    enum ProposalState {
        Pending,
        Approved,
        Rejected
    }

    struct Attestation {
        bytes32 apiId;
        address provider;
        uint256 baselineVersion;
        bytes32 baselineHash;
        uint256 candidateVersion;
        bytes32 openApiHash;
        bytes32 reportHash;
        bool hasBreaking;
        bytes32 strategyId;
        uint256 policyVersion;
        bytes32 nonce;
        uint256 expiresAt;
    }

    struct Proposal {
        bool exists;
        uint256 proposalId;
        bytes32 apiId;
        address provider;
        uint256 baselineVersion;
        bytes32 baselineHash;
        uint256 candidateVersion;
        bytes32 openApiHash;
        bytes32 reportHash;
        bool hasBreaking;
        bytes32 strategyId;
        uint256 policyVersion;
        bytes32 attestationDigest;
        address notarySigner;
        ProposalState state;
        uint256 createdAt;
        uint256 deadline;
        uint256 finalizedAt;
        uint256 eligibleConsumerCount;
        uint256 objectionThreshold;
        uint256 objectionCount;
    }

    struct ReleaseAuthorization {
        bool authorized;
        bytes32 openApiHash;
    }

    struct CompatibilityPolicy {
        bytes32 strategyId;
        uint256 policyVersion;
    }

    enum NotaryKeyStatus {
        Unregistered,
        Standby,
        Active,
        Retired
    }

    address private immutable _registryAddress;
    uint256 public immutable objectionWindowDuration;

    address public activeNotary;

    uint256 private _nextProposalId = 1;
    CompatibilityPolicy private _currentPolicy;

    mapping(bytes32 => Api) private _apis;
    mapping(uint256 => Proposal) private _proposals;
    mapping(bytes32 => bool) private _usedNonces;
    mapping(uint256 => address[]) private _proposalConsumers;
    mapping(uint256 => mapping(address => bool)) private _snapshotEligibility;
    mapping(uint256 => mapping(address => bool)) private _objections;
    mapping(bytes32 => mapping(uint256 => ReleaseAuthorization)) private _authorizedReleases;
    mapping(address => NotaryKeyStatus) private _notaryKeys;
    EnumerableSet.AddressSet private _standbyNotaries;

    event ApiRegistered(bytes32 indexed apiId, address indexed provider, string apiName);
    event ProposalCreated(
        uint256 indexed proposalId,
        bytes32 indexed apiId,
        address indexed provider,
        uint256 candidateVersion,
        bytes32 openApiHash,
        bool hasBreaking
    );
    event ObjectionWindowOpened(
        uint256 indexed proposalId,
        bytes32 indexed apiId,
        uint256 eligibleConsumerCount,
        uint256 objectionThreshold,
        uint256 deadline
    );
    event ObjectionSubmitted(
        uint256 indexed proposalId,
        address indexed consumer,
        uint256 objectionCount
    );
    event ProposalFinalized(
        uint256 indexed proposalId,
        bytes32 indexed apiId,
        ProposalState finalState,
        uint256 objectionCount
    );
    event ReleaseAuthorized(
        bytes32 indexed apiId,
        uint256 indexed version,
        bytes32 openApiHash
    );
    event CompatibilityPolicyUpdated(
        bytes32 indexed previousStrategyId,
        uint256 previousVersion,
        bytes32 indexed newStrategyId,
        uint256 newVersion
    );
    event NotaryKeyRegistered(address indexed key);
    event NotaryKeyActivated(address indexed key);
    event NotaryKeyRetired(address indexed key);
    event NotaryRotated(address indexed previousKey, address indexed newKey);
    event NotaryRevoked(address indexed previousKey);

    error ApiNotFound(bytes32 apiId);
    error ApiAlreadyRegistered(bytes32 apiId);
    error UnauthorizedProvider(address sender);
    error ProposalNotFound(uint256 proposalId);
    error PendingProposalExists(bytes32 apiId);
    error InvalidBaseline();
    error InvalidCandidateVersion();
    error InvalidCompatibilityPolicy();
    error InvalidNotarySignature();
    error NoActiveNotary();
    error NonceAlreadyUsed(bytes32 nonce);
    error AttestationExpired(uint256 expiresAt);
    error ConsumerNotEligible(address consumer);
    error DuplicateObjection();
    error ObjectionWindowClosed();
    error ObjectionWindowStillOpen();
    error InvalidNotaryKeyStatus();
    error StandbyLimitReached();
    error ZeroAddress();
    error NotBound();
    error InvalidConfiguration();
    error InvalidApiName();
    error InvalidProposalState();

    constructor(
        address admin,
        address registryAddress,
        uint256 objectionWindowDuration_,
        address initialNotary,
        address[] memory standbyNotaries
    ) EIP712("ContractChain", "1") {
        if (admin == address(0) || registryAddress == address(0) || initialNotary == address(0)) {
            revert ZeroAddress();
        }
        if (registryAddress.code.length == 0 || objectionWindowDuration_ == 0) {
            revert InvalidConfiguration();
        }
        if (standbyNotaries.length > MAX_STANDBY_NOTARIES) {
            revert StandbyLimitReached();
        }

        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _registryAddress = registryAddress;
        objectionWindowDuration = objectionWindowDuration_;

        bytes32 initialStrategyId = keccak256(bytes("BackwardCompatibilityStrategy"));
        _currentPolicy = CompatibilityPolicy({strategyId: initialStrategyId, policyVersion: 1});
        emit CompatibilityPolicyUpdated(bytes32(0), 0, initialStrategyId, 1);

        activeNotary = initialNotary;
        _notaryKeys[initialNotary] = NotaryKeyStatus.Active;
        emit NotaryKeyRegistered(initialNotary);
        emit NotaryKeyActivated(initialNotary);

        for (uint256 i = 0; i < standbyNotaries.length; i++) {
            address standby = standbyNotaries[i];
            if (standby == address(0)) {
                revert ZeroAddress();
            }
            if (standby == initialNotary || _notaryKeys[standby] != NotaryKeyStatus.Unregistered) {
                revert InvalidNotaryKeyStatus();
            }
            if (!_standbyNotaries.add(standby)) {
                revert InvalidNotaryKeyStatus();
            }
            _notaryKeys[standby] = NotaryKeyStatus.Standby;
            emit NotaryKeyRegistered(standby);
        }
    }

    function getRegistryAddress() external view override returns (address) {
        return _registryAddress;
    }

    function computeApiId(address provider, string calldata apiName) external pure returns (bytes32) {
        if (provider == address(0)) {
            revert ZeroAddress();
        }
        _validateApiName(apiName);
        return keccak256(abi.encode(provider, apiName));
    }

    function registerBaseline(
        address provider,
        string calldata apiName,
        bytes32 baselineHash
    ) external onlyRole(DEFAULT_ADMIN_ROLE) returns (bytes32 apiId) {
        _requireRegistryBound();
        if (provider == address(0)) {
            revert ZeroAddress();
        }
        _validateApiName(apiName);

        apiId = keccak256(abi.encode(provider, apiName));
        if (_apis[apiId].exists) {
            revert ApiAlreadyRegistered(apiId);
        }

        _apis[apiId] = Api({
            exists: true,
            provider: provider,
            apiName: apiName,
            latestApprovedVersion: 1,
            latestApprovedHash: baselineHash,
            pendingProposalId: 0
        });

        _authorizedReleases[apiId][1] = ReleaseAuthorization({
            authorized: true,
            openApiHash: baselineHash
        });

        emit ApiRegistered(apiId, provider, apiName);
        emit ReleaseAuthorized(apiId, 1, baselineHash);
    }

    function createProposal(
        Attestation calldata attestation,
        bytes calldata signature
    ) external returns (uint256 proposalId) {
        _requireRegistryBound();

        Api storage api = _apis[attestation.apiId];
        if (!api.exists) {
            revert ApiNotFound(attestation.apiId);
        }
        if (msg.sender != api.provider || attestation.provider != api.provider) {
            revert UnauthorizedProvider(msg.sender);
        }
        if (api.pendingProposalId != 0) {
            revert PendingProposalExists(attestation.apiId);
        }
        if (
            attestation.baselineVersion != api.latestApprovedVersion ||
            attestation.baselineHash != api.latestApprovedHash
        ) {
            revert InvalidBaseline();
        }
        if (attestation.candidateVersion != api.latestApprovedVersion + 1) {
            revert InvalidCandidateVersion();
        }
        if (
            attestation.strategyId != _currentPolicy.strategyId ||
            attestation.policyVersion != _currentPolicy.policyVersion
        ) {
            revert InvalidCompatibilityPolicy();
        }

        address currentNotary = activeNotary;
        if (currentNotary == address(0)) {
            revert NoActiveNotary();
        }
        if (_usedNonces[attestation.nonce]) {
            revert NonceAlreadyUsed(attestation.nonce);
        }
        if (block.timestamp >= attestation.expiresAt) {
            revert AttestationExpired(attestation.expiresAt);
        }

        bytes32 digest = _hashTypedDataV4(_structHash(attestation));
        (address signer, ECDSA.RecoverError recoverError, ) = ECDSA.tryRecover(digest, signature);
        if (recoverError != ECDSA.RecoverError.NoError || signer != currentNotary) {
            revert InvalidNotarySignature();
        }

        _usedNonces[attestation.nonce] = true;
        proposalId = _nextProposalId++;

        if (!attestation.hasBreaking) {
            _createFastTrackProposal(api, proposalId, attestation, digest, signer);
        } else {
            _openObjectionWindowProposal(api, proposalId, attestation, digest, signer);
        }
    }

    function _createFastTrackProposal(
        Api storage api,
        uint256 proposalId,
        Attestation calldata attestation,
        bytes32 digest,
        address signer
    ) private {
        uint256 nowTs = block.timestamp;
        _proposals[proposalId] = Proposal({
            exists: true,
            proposalId: proposalId,
            apiId: attestation.apiId,
            provider: attestation.provider,
            baselineVersion: attestation.baselineVersion,
            baselineHash: attestation.baselineHash,
            candidateVersion: attestation.candidateVersion,
            openApiHash: attestation.openApiHash,
            reportHash: attestation.reportHash,
            hasBreaking: false,
            strategyId: attestation.strategyId,
            policyVersion: attestation.policyVersion,
            attestationDigest: digest,
            notarySigner: signer,
            state: ProposalState.Approved,
            createdAt: nowTs,
            deadline: 0,
            finalizedAt: nowTs,
            eligibleConsumerCount: 0,
            objectionThreshold: 0,
            objectionCount: 0
        });

        api.latestApprovedVersion = attestation.candidateVersion;
        api.latestApprovedHash = attestation.openApiHash;
        _authorizedReleases[attestation.apiId][attestation.candidateVersion] =
            ReleaseAuthorization({authorized: true, openApiHash: attestation.openApiHash});

        emit ProposalCreated(
            proposalId,
            attestation.apiId,
            attestation.provider,
            attestation.candidateVersion,
            attestation.openApiHash,
            false
        );
        emit ReleaseAuthorized(
            attestation.apiId,
            attestation.candidateVersion,
            attestation.openApiHash
        );
        emit ProposalFinalized(proposalId, attestation.apiId, ProposalState.Approved, 0);
    }

    function _openObjectionWindowProposal(
        Api storage api,
        uint256 proposalId,
        Attestation calldata attestation,
        bytes32 digest,
        address signer
    ) private {
        address[] memory consumers = IConsumerDependencyRegistry(_registryAddress).getConsumers(
            attestation.apiId
        );
        uint256 eligibleCount = consumers.length;
        uint256 threshold = eligibleCount == 0 ? 0 : (eligibleCount / 2) + 1;
        uint256 createdAt = block.timestamp;
        uint256 deadline = createdAt + objectionWindowDuration;

        address[] storage snapshotList = _proposalConsumers[proposalId];
        for (uint256 i = 0; i < eligibleCount; i++) {
            address consumer = consumers[i];
            snapshotList.push(consumer);
            _snapshotEligibility[proposalId][consumer] = true;
        }

        _proposals[proposalId] = Proposal({
            exists: true,
            proposalId: proposalId,
            apiId: attestation.apiId,
            provider: attestation.provider,
            baselineVersion: attestation.baselineVersion,
            baselineHash: attestation.baselineHash,
            candidateVersion: attestation.candidateVersion,
            openApiHash: attestation.openApiHash,
            reportHash: attestation.reportHash,
            hasBreaking: true,
            strategyId: attestation.strategyId,
            policyVersion: attestation.policyVersion,
            attestationDigest: digest,
            notarySigner: signer,
            state: ProposalState.Pending,
            createdAt: createdAt,
            deadline: deadline,
            finalizedAt: 0,
            eligibleConsumerCount: eligibleCount,
            objectionThreshold: threshold,
            objectionCount: 0
        });

        api.pendingProposalId = proposalId;

        emit ProposalCreated(
            proposalId,
            attestation.apiId,
            attestation.provider,
            attestation.candidateVersion,
            attestation.openApiHash,
            true
        );
        emit ObjectionWindowOpened(
            proposalId,
            attestation.apiId,
            eligibleCount,
            threshold,
            deadline
        );
    }

    function getProposalConsumers(uint256 proposalId) external view returns (address[] memory) {
        if (!_proposals[proposalId].exists) {
            revert ProposalNotFound(proposalId);
        }
        address[] storage stored = _proposalConsumers[proposalId];
        address[] memory copy = new address[](stored.length);
        for (uint256 i = 0; i < stored.length; i++) {
            copy[i] = stored[i];
        }
        return copy;
    }

    function isEligibleConsumer(uint256 proposalId, address consumer) external view returns (bool) {
        return _snapshotEligibility[proposalId][consumer];
    }

    function submitObjection(uint256 proposalId) external {
        Proposal storage proposal = _proposals[proposalId];
        if (!proposal.exists) {
            revert ProposalNotFound(proposalId);
        }
        if (proposal.state != ProposalState.Pending) {
            revert InvalidProposalState();
        }
        if (block.timestamp >= proposal.deadline) {
            revert ObjectionWindowClosed();
        }
        if (!_snapshotEligibility[proposalId][msg.sender]) {
            revert ConsumerNotEligible(msg.sender);
        }
        if (_objections[proposalId][msg.sender]) {
            revert DuplicateObjection();
        }

        _objections[proposalId][msg.sender] = true;
        uint256 newCount = proposal.objectionCount + 1;
        proposal.objectionCount = newCount;

        emit ObjectionSubmitted(proposalId, msg.sender, newCount);
    }

    function hasObjected(uint256 proposalId, address consumer) external view returns (bool) {
        return _objections[proposalId][consumer];
    }

    function finalizeProposal(uint256 proposalId) external {
        Proposal storage proposal = _proposals[proposalId];
        if (!proposal.exists) {
            revert ProposalNotFound(proposalId);
        }
        if (proposal.state != ProposalState.Pending) {
            revert InvalidProposalState();
        }
        if (block.timestamp < proposal.deadline) {
            revert ObjectionWindowStillOpen();
        }

        Api storage api = _apis[proposal.apiId];
        if (api.pendingProposalId != proposalId) {
            revert InvalidProposalState();
        }
        if (
            api.latestApprovedVersion != proposal.baselineVersion ||
            api.latestApprovedHash != proposal.baselineHash
        ) {
            revert InvalidBaseline();
        }

        api.pendingProposalId = 0;
        proposal.finalizedAt = block.timestamp;

        bool rejected = proposal.eligibleConsumerCount > 0 &&
            proposal.objectionCount >= proposal.objectionThreshold;

        if (rejected) {
            proposal.state = ProposalState.Rejected;
            emit ProposalFinalized(
                proposalId,
                proposal.apiId,
                ProposalState.Rejected,
                proposal.objectionCount
            );
        } else {
            proposal.state = ProposalState.Approved;
            api.latestApprovedVersion = proposal.candidateVersion;
            api.latestApprovedHash = proposal.openApiHash;
            _authorizedReleases[proposal.apiId][proposal.candidateVersion] = ReleaseAuthorization({
                authorized: true,
                openApiHash: proposal.openApiHash
            });

            emit ReleaseAuthorized(
                proposal.apiId,
                proposal.candidateVersion,
                proposal.openApiHash
            );
            emit ProposalFinalized(
                proposalId,
                proposal.apiId,
                ProposalState.Approved,
                proposal.objectionCount
            );
        }
    }

    function isReleaseAuthorized(
        bytes32 apiId,
        uint256 version,
        bytes32 runtimeHash
    ) external view returns (bool) {
        ReleaseAuthorization storage releaseAuth = _authorizedReleases[apiId][version];
        return releaseAuth.authorized && releaseAuth.openApiHash == runtimeHash;
    }

    function getAuthorizedRelease(
        bytes32 apiId,
        uint256 version
    ) external view returns (bool authorized, bytes32 openApiHash) {
        ReleaseAuthorization storage releaseAuth = _authorizedReleases[apiId][version];
        return (releaseAuth.authorized, releaseAuth.openApiHash);
    }

    function setCompatibilityPolicy(bytes32 newStrategyId) external onlyRole(DEFAULT_ADMIN_ROLE) {
        CompatibilityPolicy storage policy = _currentPolicy;
        bytes32 previousStrategyId = policy.strategyId;
        uint256 previousVersion = policy.policyVersion;
        uint256 nextVersion = previousVersion + 1;

        policy.strategyId = newStrategyId;
        policy.policyVersion = nextVersion;

        emit CompatibilityPolicyUpdated(
            previousStrategyId,
            previousVersion,
            newStrategyId,
            nextVersion
        );
    }

    function getCompatibilityPolicy()
        external
        view
        returns (bytes32 strategyId, uint256 policyVersion)
    {
        CompatibilityPolicy storage policy = _currentPolicy;
        return (policy.strategyId, policy.policyVersion);
    }

    function registerStandbyNotary(address key) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (key == address(0)) {
            revert ZeroAddress();
        }
        if (_notaryKeys[key] != NotaryKeyStatus.Unregistered) {
            revert InvalidNotaryKeyStatus();
        }
        if (_standbyNotaries.length() >= MAX_STANDBY_NOTARIES) {
            revert StandbyLimitReached();
        }

        _standbyNotaries.add(key);
        _notaryKeys[key] = NotaryKeyStatus.Standby;
        emit NotaryKeyRegistered(key);
    }

    function retireStandbyNotary(address key) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (_notaryKeys[key] != NotaryKeyStatus.Standby) {
            revert InvalidNotaryKeyStatus();
        }

        _standbyNotaries.remove(key);
        _notaryKeys[key] = NotaryKeyStatus.Retired;
        emit NotaryKeyRetired(key);
    }

    function rotateNotary(address newKey) external onlyRole(DEFAULT_ADMIN_ROLE) {
        address currentNotary = activeNotary;
        if (currentNotary == address(0)) {
            revert NoActiveNotary();
        }
        if (_notaryKeys[newKey] != NotaryKeyStatus.Standby) {
            revert InvalidNotaryKeyStatus();
        }

        _standbyNotaries.remove(newKey);
        _notaryKeys[currentNotary] = NotaryKeyStatus.Retired;
        _notaryKeys[newKey] = NotaryKeyStatus.Active;
        activeNotary = newKey;

        emit NotaryKeyRetired(currentNotary);
        emit NotaryKeyActivated(newKey);
        emit NotaryRotated(currentNotary, newKey);
    }

    function revokeActiveNotary() external onlyRole(DEFAULT_ADMIN_ROLE) {
        address currentNotary = activeNotary;
        if (currentNotary == address(0)) {
            revert NoActiveNotary();
        }

        _notaryKeys[currentNotary] = NotaryKeyStatus.Retired;
        activeNotary = address(0);

        emit NotaryKeyRetired(currentNotary);
        emit NotaryRevoked(currentNotary);
    }

    function activateStandbyNotary(address key) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (activeNotary != address(0)) {
            revert InvalidNotaryKeyStatus();
        }
        if (_notaryKeys[key] != NotaryKeyStatus.Standby) {
            revert InvalidNotaryKeyStatus();
        }

        _standbyNotaries.remove(key);
        _notaryKeys[key] = NotaryKeyStatus.Active;
        activeNotary = key;

        emit NotaryKeyActivated(key);
    }

    function getNotaryKeyStatus(address key) external view returns (NotaryKeyStatus) {
        return _notaryKeys[key];
    }

    function getStandbyNotaries() external view returns (address[] memory) {
        return _standbyNotaries.values();
    }

    function getStandbyCount() external view returns (uint256) {
        return _standbyNotaries.length();
    }

    function apiExists(bytes32 apiId) external view override returns (bool) {
        return _apis[apiId].exists;
    }

    function getApi(bytes32 apiId) external view returns (Api memory) {
        Api storage api = _apis[apiId];
        if (!api.exists) {
            revert ApiNotFound(apiId);
        }
        return api;
    }

    function getApiProvider(bytes32 apiId) external view override returns (address) {
        Api storage api = _apis[apiId];
        if (!api.exists) {
            revert ApiNotFound(apiId);
        }
        return api.provider;
    }

    function getBaseline(
        bytes32 apiId
    ) external view returns (uint256 version, bytes32 openApiHash) {
        Api storage api = _apis[apiId];
        if (!api.exists) {
            revert ApiNotFound(apiId);
        }
        return (api.latestApprovedVersion, api.latestApprovedHash);
    }

    function getPendingProposalId(bytes32 apiId) external view returns (uint256) {
        Api storage api = _apis[apiId];
        if (!api.exists) {
            revert ApiNotFound(apiId);
        }
        return api.pendingProposalId;
    }

    function getProposal(uint256 proposalId) external view returns (Proposal memory) {
        Proposal storage proposal = _proposals[proposalId];
        if (!proposal.exists) {
            revert ProposalNotFound(proposalId);
        }
        return proposal;
    }

    function isNonceUsed(bytes32 nonce) external view returns (bool) {
        return _usedNonces[nonce];
    }

    function _requireRegistryBound() private view {
        if (_registryAddress.code.length == 0) {
            revert NotBound();
        }
        (bool success, bytes memory returnData) = _registryAddress.staticcall(
            abi.encodeCall(IConsumerDependencyRegistry.getGovernanceAddress, ())
        );
        if (!success || returnData.length != 32) {
            revert NotBound();
        }
        uint256 word = abi.decode(returnData, (uint256));
        if (word >> 160 != 0 || address(uint160(word)) != address(this)) {
            revert NotBound();
        }
    }

    function _structHash(Attestation calldata a) private pure returns (bytes32) {
        return
            keccak256(
                abi.encode(
                    _ATTESTATION_TYPEHASH,
                    a.apiId,
                    a.provider,
                    a.baselineVersion,
                    a.baselineHash,
                    a.candidateVersion,
                    a.openApiHash,
                    a.reportHash,
                    a.hasBreaking,
                    a.strategyId,
                    a.policyVersion,
                    a.nonce,
                    a.expiresAt
                )
            );
    }

    function _validateApiName(string calldata apiName) private pure {
        bytes memory data = bytes(apiName);
        uint256 len = data.length;
        if (len == 0 || len > MAX_API_NAME_LENGTH) {
            revert InvalidApiName();
        }

        bool previousWasHyphen = false;
        for (uint256 i = 0; i < len; i++) {
            bytes1 ch = data[i];
            bool isLower = ch >= 0x61 && ch <= 0x7A; // a-z
            bool isDigit = ch >= 0x30 && ch <= 0x39; // 0-9
            if (isLower || isDigit) {
                previousWasHyphen = false;
            } else if (ch == 0x2D) {
                // '-' non ammesso all'inizio, alla fine o consecutivo
                if (i == 0 || i == len - 1 || previousWasHyphen) {
                    revert InvalidApiName();
                }
                previousWasHyphen = true;
            } else {
                revert InvalidApiName();
            }
        }
    }
}