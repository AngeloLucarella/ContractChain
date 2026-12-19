class BlockchainAdapterError(Exception):
    """Errore base del Blockchain Adapter."""


class ManifestError(BlockchainAdapterError):
    """Manifest o ABI non validi, mancanti o incoerenti."""


class RpcConnectionError(BlockchainAdapterError):
    """Errore di connessione o trasporto verso il nodo RPC."""


class RpcTimeoutError(BlockchainAdapterError):
    """Timeout durante una chiamata RPC."""


class ContractCallError(BlockchainAdapterError):
    """Revert on-chain, decodifica fallita o risposta ABI non valida."""

    def __init__(
        self,
        message: str,
        *,
        contract: str | None = None,
        function_name: str | None = None,
        error_name: str | None = None,
        raw_data: str | None = None,
    ) -> None:
        super().__init__(message)
        self.contract = contract
        self.function_name = function_name
        self.error_name = error_name
        self.raw_data = raw_data
