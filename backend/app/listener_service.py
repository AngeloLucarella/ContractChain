import logging

from app.main import build_runtime
from app.infrastructure.blockchain.event_listener import BlockchainEventListener
from app.infrastructure.blockchain.event_models import ListenerConfig
from app.infrastructure.blockchain.event_store_sqlite import SQLiteEventStore
from app.infrastructure.persistence import DeploymentRepository

logging.basicConfig(level=logging.INFO)

runtime = build_runtime()

with runtime.database.connection() as conn:
    deployment = DeploymentRepository(conn).require_active()

listener = BlockchainEventListener(
    config=ListenerConfig(
        deployment_id=runtime.deployment_id,
        chain_id=int(deployment["chain_id"]),
        governance_address=deployment["governance_address"],
        registry_address=deployment["registry_address"],
        deployment_block=min(
            int(deployment["governance_deployment_block"]),
            int(deployment["registry_deployment_block"]),
        ),
        poll_interval_seconds=2.0,
    ),
    adapter=runtime.blockchain,
    store=SQLiteEventStore(runtime.database),
)

print("ContractChain Listener avviato", flush=True)
listener.run_forever()
