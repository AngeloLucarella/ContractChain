import type { Hex } from "viem";
import { BaseError } from "viem";
import type { Config } from "wagmi";
import { waitForTransactionReceipt } from "wagmi/actions";

export function formatTxError(err: unknown, fallback = "Errore transazione on-chain"): string {
  if (err instanceof BaseError) {
    return err.shortMessage || err.message || fallback;
  }
  if (err instanceof Error) {
    return err.message || fallback;
  }
  return fallback;
}

export async function waitForReceiptWithFeedback(
  config: Config,
  hash: Hex,
  onSubmitted?: (hash: Hex) => void,
) {
  onSubmitted?.(hash);
  const receipt = await waitForTransactionReceipt(config, { hash });
  if (receipt.status === "reverted") {
    throw new Error(`Transazione revertita on-chain (${hash})`);
  }
  return receipt;
}
