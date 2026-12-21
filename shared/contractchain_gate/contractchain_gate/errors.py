from __future__ import annotations


class DeploymentGateError(Exception):
    """Errore base Fail-Closed del Deployment Gate."""


class GateConfigError(DeploymentGateError):
    """Configurazione o identita di release non valida."""


class GateManifestError(DeploymentGateError):
    """Manifest pubblico mancante, corrotto o incoerente."""


class GateOpenApiError(DeploymentGateError):
    """Specifica OpenAPI runtime non valida o hash non calcolabile."""


class GateRpcError(DeploymentGateError):
    """Errore, timeout o esaurimento budget RPC."""


class GateAuthorizationError(DeploymentGateError):
    """Release non autorizzata o manomessa rispetto alla governance on-chain."""
