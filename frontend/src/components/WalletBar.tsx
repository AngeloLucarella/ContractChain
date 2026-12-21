import { useAccount, useChainId, useConnect, useDisconnect } from "wagmi";
import { hardhat } from "wagmi/chains";

interface WalletBarProps {
  apiKey: string;
  onApiKeyChange: (value: string) => void;
}

export function WalletBar({ apiKey, onApiKeyChange }: WalletBarProps) {
  const { address, isConnected } = useAccount();
  const chainId = useChainId();
  const { connect, connectors, isPending } = useConnect();
  const { disconnect } = useDisconnect();

  const wrongNetwork = isConnected && chainId !== hardhat.id;

  return (
    <header className="wallet-bar">
      <div className="wallet-status">
        {isConnected ? (
          <>
            <span className="badge">Wallet: {address?.slice(0, 6)}...{address?.slice(-4)}</span>
            <span className={wrongNetwork ? "badge warn" : "badge ok"}>
              {wrongNetwork ? `Rete errata (chain ${chainId})` : `Chain ${chainId}`}
            </span>
            <button type="button" onClick={() => disconnect()}>
              Disconnetti
            </button>
          </>
        ) : (
          <button
            type="button"
            disabled={isPending || connectors.length === 0}
            onClick={() => connect({ connector: connectors[0] })}
          >
            {isPending ? "Connessione..." : "Connetti MetaMask"}
          </button>
        )}
      </div>
      <label className="apikey-box">
        <span>API Key</span>
        <input
          type="password"
          value={apiKey}
          onChange={(e) => onApiKeyChange(e.target.value)}
          placeholder="Bearer token"
        />
      </label>
    </header>
  );
}
