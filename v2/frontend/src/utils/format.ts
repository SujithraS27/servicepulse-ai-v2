/** Shared en-US number, integer, currency, and safe percentage formatters (never en-IN, never "$-X.XX", never "NaN%"). */

export function fmtInt(n: number | null | undefined, fallback = "—"): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return fallback;
  return Math.round(n).toLocaleString("en-US");
}

export function fmtNum(n: number | null | undefined, decimals = 1, fallback = "—"): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return fallback;
  return n.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function fmtPct(n: number | null | undefined, decimals = 1, fallback = "—"): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return fallback;
  return `${(n * 100).toFixed(decimals)}%`;
}

export function safeRatioPct(numerator: number, denominator: number, decimals = 1, fallback = "—"): string {
  if (!Number.isFinite(numerator) || !Number.isFinite(denominator) || denominator <= 0) return fallback;
  return `${((numerator / denominator) * 100).toFixed(decimals)}%`;
}

export function fmtUsd(n: number | null | undefined, decimals = 2, showPlus = false, fallback = "—"): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return fallback;
  const rounded = decimals === 0 ? Math.round(n) : Number(n.toFixed(decimals));
  const absStr = Math.abs(rounded).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  if (rounded < 0) return `-$${absStr}`;
  if (rounded > 0 && showPlus) return `+$${absStr}`;
  return `$${absStr}`;
}
