from __future__ import annotations

from typing import Protocol, Sequence
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import BadFunctionCallOutput, ContractLogicError, Web3RPCError
from web3.types import FilterParams

from backend.app.infrastructure.blockchain.errors import (
    ContractCallError,
    ManifestError,
    RpcConnectionError,
    RpcTimeoutError,
)
from backend.app.infrastructure.blockchain.manifest import DeploymentManifest
from backend.app.infrastructure.blockchain.models import (
    ApiRecord,
    AuthorizedReleaseRecord,
    BaselineRecord,
    BlockInfo,
    CompatibilityPolicyRecord,
    NotaryConfigRecord,
    NotaryKeyStatus,
    ProposalRecord,
    ProposalState,
    RawLogEvent,
)


class BlockchainAccessInterface(Protocol):
    def verify_context(self) -> None: ...
    def get_chain_id(self) -> int: ...
    def get_latest_block(self) -> BlockInfo: ...
    def get_block_by_number(self, block_number: int) -> BlockInfo: ...
    def compute_api_id(self, provider: str, api_name: str) -> str: ...
    def api_exists(self, api_id: str) -> bool: ...
    def get_api(self, api_id: str) -> ApiRecord: ...
    def get_baseline(self, api_id: str) -> BaselineRecord: ...
    def get_authorized_release(self, api_id: str, version: int) -> AuthorizedReleaseRecord: ...
    def is_release_authorized(self, api_id: str, version: int, runtime_hash: str) -> bool: ...
    def get_consumers(self, api_id: str) -> tuple[str, ...]: ...
    def get_consumer_count(self, api_id: str) -> int: ...
    def is_consumer(self, api_id: str, consumer: str) -> bool: ...
    def get_proposal(self, proposal_id: int) -> ProposalRecord: ...
    def get_proposal_consumers(self, proposal_id: int) -> tuple[str, ...]: ...
    def is_eligible_consumer(self, proposal_id: int, consumer: str) -> bool: ...
    def has_objected(self, proposal_id: int, consumer: str) -> bool: ...
    def get_compatibility_policy(self) -> CompatibilityPolicyRecord: ...
    def get_notary_config(self) -> NotaryConfigRecord: ...
    def get_notary_key_status(self, key: str) -> NotaryKeyStatus: ...
    def get_logs(self, from_block: int, to_block: int) -> tuple[RawLogEvent, ...]: ...


def _to_bytes32_hex(value: bytes | str) -> bytes:
    if isinstance(value, bytes):
        if len(value) != 32:
            raise ValueError("bytes32 deve essere lungo esattamente 32 byte.")
        return value
    hex_str = value[2:] if value.startswith(("0x", "0X")) else value
    raw = bytes.fromhex(hex_str)
    if len(raw) != 32:
        raise ValueError("bytes32 esadecimale deve essere lungo esattamente 32 byte.")
    return raw


def _bytes_to_hex(value: bytes | str) -> str:
    if isinstance(value, str):
        return value.lower() if value.startswith("0x") else f"0x{value.lower()}"
    return f"0x{value.hex().lower()}"


class BlockchainAdapter:
    """Adapter Python read-only verso APIGovernance e ConsumerDependencyRegistry."""

    def __init__(
        self,
        web3: Web3,
        manifest: DeploymentManifest,
        *,
        request_timeout_seconds: float = 10.0,
    ) -> None:
        self._web3 = web3
        self._manifest = manifest
        self._timeout = request_timeout_seconds
        self._governance: Contract = web3.eth.contract(
            address=manifest.governance.address,
            abi=list(manifest.governance.abi),
        )
        self._registry: Contract = web3.eth.contract(
            address=manifest.registry.address,
            abi=list(manifest.registry.abi),
        )

    @property
    def manifest(self) -> DeploymentManifest:
        return self._manifest

    def _call(self, contract_name: str, fn_name: str, fn_call) -> object:
        try:
            return fn_call.call()
        except TimeoutError as exc:
            raise RpcTimeoutError(f"Timeout RPC su {contract_name}.{fn_name}: {exc}") from exc
        except ContractLogicError as exc:
            raise ContractCallError(
                f"Revert on-chain su {contract_name}.{fn_name}: {exc}",
                contract=contract_name,
                function_name=fn_name,
            ) from exc
        except BadFunctionCallOutput as exc:
            raise ContractCallError(
                f"Risposta ABI non valida su {contract_name}.{fn_name}: {exc}",
                contract=contract_name,
                function_name=fn_name,
            ) from exc
        except Web3RPCError as exc:
            raise RpcConnectionError(f"Errore RPC su {contract_name}.{fn_name}: {exc}") from exc
        except OSError as exc:
            raise RpcConnectionError(f"Errore di rete su {contract_name}.{fn_name}: {exc}") from exc

    def verify_context(self) -> None:
        chain_id = self.get_chain_id()
        if chain_id != self._manifest.chain_id:
            raise ManifestError(
                f"Chain ID del nodo ({chain_id}) diverso dal manifest ({self._manifest.chain_id})."
            )

        for name, addr in (
            ("APIGovernance", self._manifest.governance.address),
            ("ConsumerDependencyRegistry", self._manifest.registry.address),
        ):
            try:
                code = self._web3.eth.get_code(Web3.to_checksum_address(addr))
            except TimeoutError as exc:
                raise RpcTimeoutError(f"Timeout get_code per {name}: {exc}") from exc
            except (Web3RPCError, OSError) as exc:
                raise RpcConnectionError(f"Errore get_code per {name}: {exc}") from exc

            if not code or len(code) == 0:
                raise ManifestError(f"Nessun bytecode trovato per {name} all'indirizzo {addr}.")

        bound_gov = self._call(
            "ConsumerDependencyRegistry",
            "getGovernanceAddress",
            self._registry.functions.getGovernanceAddress(),
        )
        if Web3.to_checksum_address(str(bound_gov)) != self._manifest.governance.address:
            raise ManifestError(
                "ConsumerDependencyRegistry non è collegato all'APIGovernance del manifest."
            )

        bound_reg = self._call(
            "APIGovernance",
            "getRegistryAddress",
            self._governance.functions.getRegistryAddress(),
        )
        if Web3.to_checksum_address(str(bound_reg)) != self._manifest.registry.address:
            raise ManifestError(
                "APIGovernance non è collegato al ConsumerDependencyRegistry del manifest."
            )

    def get_chain_id(self) -> int:
        try:
            return int(self._web3.eth.chain_id)
        except TimeoutError as exc:
            raise RpcTimeoutError(f"Timeout eth_chainId: {exc}") from exc
        except (Web3RPCError, OSError) as exc:
            raise RpcConnectionError(f"Errore eth_chainId: {exc}") from exc

    def get_latest_block(self) -> BlockInfo:
        try:
            block = self._web3.eth.get_block("latest")
        except TimeoutError as exc:
            raise RpcTimeoutError(f"Timeout get_block(latest): {exc}") from exc
        except (Web3RPCError, OSError) as exc:
            raise RpcConnectionError(f"Errore get_block(latest): {exc}") from exc
        return BlockInfo(
            number=int(block["number"]),
            block_hash=_bytes_to_hex(block["hash"]),
            timestamp=int(block["timestamp"]),
        )

    def get_block_by_number(self, block_number: int) -> BlockInfo:
        try:
            block = self._web3.eth.get_block(block_number)
        except TimeoutError as exc:
            raise RpcTimeoutError(f"Timeout get_block({block_number}): {exc}") from exc
        except (Web3RPCError, OSError) as exc:
            raise RpcConnectionError(f"Errore get_block({block_number}): {exc}") from exc
        return BlockInfo(
            number=int(block["number"]),
            block_hash=_bytes_to_hex(block["hash"]),
            timestamp=int(block["timestamp"]),
        )

    def compute_api_id(self, provider: str, api_name: str) -> str:
        checksum_provider = Web3.to_checksum_address(provider)
        result = self._call(
            "APIGovernance",
            "computeApiId",
            self._governance.functions.computeApiId(checksum_provider, api_name),
        )
        return _bytes_to_hex(result)  # type: ignore[arg-type]

    def api_exists(self, api_id: str) -> bool:
        result = self._call(
            "APIGovernance",
            "apiExists",
            self._governance.functions.apiExists(_to_bytes32_hex(api_id)),
        )
        return bool(result)

    def get_api(self, api_id: str) -> ApiRecord:
        api_bytes = _to_bytes32_hex(api_id)
        raw = self._call(
            "APIGovernance",
            "getApi",
            self._governance.functions.getApi(api_bytes),
        )
        assert isinstance(raw, (tuple, list))
        return ApiRecord(
            api_id=_bytes_to_hex(api_bytes),
            exists=bool(raw[0]),
            provider=Web3.to_checksum_address(str(raw[1])),
            api_name=str(raw[2]),
            latest_approved_version=int(raw[3]),
            latest_approved_hash=_bytes_to_hex(raw[4]),
            pending_proposal_id=int(raw[5]),
        )

    def get_baseline(self, api_id: str) -> BaselineRecord:
        api_bytes = _to_bytes32_hex(api_id)
        raw = self._call(
            "APIGovernance",
            "getBaseline",
            self._governance.functions.getBaseline(api_bytes),
        )
        assert isinstance(raw, (tuple, list))
        return BaselineRecord(
            api_id=_bytes_to_hex(api_bytes),
            version=int(raw[0]),
            open_api_hash=_bytes_to_hex(raw[1]),
        )

    def get_authorized_release(self, api_id: str, version: int) -> AuthorizedReleaseRecord:
        api_bytes = _to_bytes32_hex(api_id)
        raw = self._call(
            "APIGovernance",
            "getAuthorizedRelease",
            self._governance.functions.getAuthorizedRelease(api_bytes, version),
        )
        assert isinstance(raw, (tuple, list))
        return AuthorizedReleaseRecord(
            api_id=_bytes_to_hex(api_bytes),
            version=int(version),
            authorized=bool(raw[0]),
            open_api_hash=_bytes_to_hex(raw[1]),
        )

    def is_release_authorized(self, api_id: str, version: int, runtime_hash: str) -> bool:
        result = self._call(
            "APIGovernance",
            "isReleaseAuthorized",
            self._governance.functions.isReleaseAuthorized(
                _to_bytes32_hex(api_id),
                version,
                _to_bytes32_hex(runtime_hash),
            ),
        )
        return bool(result)

    def get_consumers(self, api_id: str) -> tuple[str, ...]:
        raw = self._call(
            "ConsumerDependencyRegistry",
            "getConsumers",
            self._registry.functions.getConsumers(_to_bytes32_hex(api_id)),
        )
        assert isinstance(raw, (tuple, list))
        return tuple(Web3.to_checksum_address(str(addr)) for addr in raw)

    def get_consumer_count(self, api_id: str) -> int:
        result = self._call(
            "ConsumerDependencyRegistry",
            "getConsumerCount",
            self._registry.functions.getConsumerCount(_to_bytes32_hex(api_id)),
        )
        return int(result)  # type: ignore[arg-type]

    def is_consumer(self, api_id: str, consumer: str) -> bool:
        result = self._call(
            "ConsumerDependencyRegistry",
            "isConsumer",
            self._registry.functions.isConsumer(
                _to_bytes32_hex(api_id),
                Web3.to_checksum_address(consumer),
            ),
        )
        return bool(result)

    def get_proposal(self, proposal_id: int) -> ProposalRecord:
        raw = self._call(
            "APIGovernance",
            "getProposal",
            self._governance.functions.getProposal(proposal_id),
        )
        assert isinstance(raw, (tuple, list))
        return ProposalRecord(
            exists=bool(raw[0]),
            proposal_id=int(raw[1]),
            api_id=_bytes_to_hex(raw[2]),
            provider=Web3.to_checksum_address(str(raw[3])),
            baseline_version=int(raw[4]),
            baseline_hash=_bytes_to_hex(raw[5]),
            candidate_version=int(raw[6]),
            open_api_hash=_bytes_to_hex(raw[7]),
            report_hash=_bytes_to_hex(raw[8]),
            has_breaking=bool(raw[9]),
            strategy_id=_bytes_to_hex(raw[10]),
            policy_version=int(raw[11]),
            attestation_digest=_bytes_to_hex(raw[12]),
            notary_signer=Web3.to_checksum_address(str(raw[13])),
            state=ProposalState(int(raw[14])),
            created_at=int(raw[15]),
            deadline=int(raw[16]),
            finalized_at=int(raw[17]),
            eligible_consumer_count=int(raw[18]),
            objection_threshold=int(raw[19]),
            objection_count=int(raw[20]),
        )

    def get_proposal_consumers(self, proposal_id: int) -> tuple[str, ...]:
        raw = self._call(
            "APIGovernance",
            "getProposalConsumers",
            self._governance.functions.getProposalConsumers(proposal_id),
        )
        assert isinstance(raw, (tuple, list))
        return tuple(Web3.to_checksum_address(str(addr)) for addr in raw)

    def is_eligible_consumer(self, proposal_id: int, consumer: str) -> bool:
        result = self._call(
            "APIGovernance",
            "isEligibleConsumer",
            self._governance.functions.isEligibleConsumer(
                proposal_id,
                Web3.to_checksum_address(consumer),
            ),
        )
        return bool(result)

    def has_objected(self, proposal_id: int, consumer: str) -> bool:
        result = self._call(
            "APIGovernance",
            "hasObjected",
            self._governance.functions.hasObjected(
                proposal_id,
                Web3.to_checksum_address(consumer),
            ),
        )
        return bool(result)

    def get_compatibility_policy(self) -> CompatibilityPolicyRecord:
        raw = self._call(
            "APIGovernance",
            "getCompatibilityPolicy",
            self._governance.functions.getCompatibilityPolicy(),
        )
        assert isinstance(raw, (tuple, list))
        return CompatibilityPolicyRecord(
            strategy_id=_bytes_to_hex(raw[0]),
            policy_version=int(raw[1]),
        )

    def get_notary_config(self) -> NotaryConfigRecord:
        active = self._call(
            "APIGovernance",
            "activeNotary",
            self._governance.functions.activeNotary(),
        )
        standby_raw = self._call(
            "APIGovernance",
            "getStandbyNotaries",
            self._governance.functions.getStandbyNotaries(),
        )
        standby_count = self._call(
            "APIGovernance",
            "getStandbyCount",
            self._governance.functions.getStandbyCount(),
        )
        assert isinstance(standby_raw, (tuple, list))
        return NotaryConfigRecord(
            active_notary=Web3.to_checksum_address(str(active)),
            standby_notaries=tuple(Web3.to_checksum_address(str(addr)) for addr in standby_raw),
            standby_count=int(standby_count),  # type: ignore[arg-type]
            max_standby_notaries=self._manifest.max_standby_notaries,
        )

    def get_notary_key_status(self, key: str) -> NotaryKeyStatus:
        raw = self._call(
            "APIGovernance",
            "getNotaryKeyStatus",
            self._governance.functions.getNotaryKeyStatus(Web3.to_checksum_address(key)),
        )
        return NotaryKeyStatus(int(raw))  # type: ignore[arg-type]

    def get_logs(self, from_block: int, to_block: int) -> tuple[RawLogEvent, ...]:
        events: list[RawLogEvent] = []
        contracts: Sequence[tuple[str, Contract]] = (
            ("APIGovernance", self._governance),
            ("ConsumerDependencyRegistry", self._registry),
        )
        for contract_name, contract in contracts:
            params: FilterParams = {
                "fromBlock": from_block,
                "toBlock": to_block,
                "address": contract.address,
            }
            try:
                logs = self._web3.eth.get_logs(params)
            except TimeoutError as exc:
                raise RpcTimeoutError(f"Timeout get_logs per {contract_name}: {exc}") from exc
            except (Web3RPCError, OSError) as exc:
                raise RpcConnectionError(f"Errore get_logs per {contract_name}: {exc}") from exc

            for log in logs:
                decoded = None
                for event_abi in contract.abi:
                    if event_abi.get("type") != "event":
                        continue
                    try:
                        event_cls = getattr(contract.events, event_abi["name"])
                        decoded = event_cls().process_log(log)
                        break
                    except Exception:
                        continue

                if decoded is None:
                    raise ContractCallError(
                        f"Impossibile decodificare log per {contract_name}",
                        contract=contract_name,
                    )

                args_dict = {
                    k: (_bytes_to_hex(v) if isinstance(v, (bytes, bytearray)) else v)
                    for k, v in dict(decoded["args"]).items()
                }
                events.append(
                    RawLogEvent(
                        chain_id=self._manifest.chain_id,
                        contract_address=Web3.to_checksum_address(str(log["address"])),
                        contract_name=contract_name,
                        event_name=str(decoded["event"]),
                        block_number=int(log["blockNumber"]),
                        block_hash=_bytes_to_hex(log["blockHash"]),
                        transaction_hash=_bytes_to_hex(log["transactionHash"]),
                        transaction_index=int(log["transactionIndex"]),
                        log_index=int(log["logIndex"]),
                        args=args_dict,
                    )
                )

        events.sort(
            key=lambda e: (e.block_number, e.transaction_index, e.log_index, e.contract_name)
        )
        return tuple(events)
