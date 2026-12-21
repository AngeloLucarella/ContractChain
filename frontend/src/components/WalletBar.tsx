import { useState } from "react";
import { useAccount, useChainId, useConnect, useDisconnect, useSwitchChain } from "wagmi";
import { hardhat } from "wagmi/chains";
import { isWalletIdentityMatch } from "../lib/apiClient";

interface WalletBarProps {
  apiKey: string;
  onApiKeyChange: (value: string) => void;
}

export function WalletBar({ apiKey, onApiKeyChange }: WalletBarProps) {
  const [expectedAddress, setExpectedAddress] = useState("");
  const { address, isConnected } = useAccount();
  const chainId = useChainId();
  const { connect, connectors, isPending } = useConnect();
  const { disconnect } = useDisconnect();
  const { switchChain, isPending: isSwitching } = useSwitchChain();

  const wrongNetwork = isConnected && chainId !== hardhat.id;
  const hasExpected = expectedAddress.trim().length > 0;
  const identityMismatch = isConnected && hasExpected && !isWalletIdentityMatch(address, expectedAddress);

  return (
    <header className="wallet-bar">
      <div className="wallet-status">
        {isConnected ? (
          <>
            <span className="badge">Wallet: {address?.slice(0, 6)}...{address?.slice(-4)}</span>
            <span className={wrongNetwork ? "badge warn" : "badge ok"}>
              {wrongNetwork ? `Rete errata (chain ${chainId})` : `Chain ${chainId}`}
            </span>
            {wrongNetwork && (
              <button
                type="button"
                disabled={isSwitching}
                onClick={() => switchChain({ chainId: hardhat.id })}
              >
                {isSwitching ? "Cambio rete..." : "Passa a Hardhat"}
              </button>
            )}
            {hasExpected && (
              <span className={identityMismatch ? "badge warn" : "badge ok"}>
                {identityMismatch ? "Mismatch wallet/identità" : "Identità verificata"}
              </span>
            )}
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
      <div className="auth-controls">
        <label className="apikey-box">
          <span>API Key</span>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => onApiKeyChange(e.target.value)}
            placeholder="Bearer token"
          />
        </label>
        <label className="apikey-box">
          <span>Wallet atteso</span>
          <input
            type="text"
            value={expectedAddress}
            onChange={(e) => setExpectedAddress(e.target.value)}
            placeholder="0x... (opzionale)"
          />
        </label>
      </div>
    </header>
  );
}