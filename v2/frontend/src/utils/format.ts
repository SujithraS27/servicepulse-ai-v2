/** Shared en-US number, integer, and currency formatters (never en-IN, never "$-X.XX"). */

export function fmtInt(n: number): string {
  return Math.round(n).toLocaleString("en-US");
}

export function fmtNum(n: number, decimals = 1): string {
  return n.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function fmtUsd(n: number, decimals = 2, showPlus = false): string {
  const rounded = decimals === 0 ? Math.round(n) : Number(n.toFixed(decimals));
  const absStr = Math.abs(rounded).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (rounded < 0) return `-$${absStr}`;
  if (rounded > 0 && showPlus) return `+$${absStr}`;
  return `$${absStr}`;
}
