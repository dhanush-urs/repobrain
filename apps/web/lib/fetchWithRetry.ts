/**
 * fetchWithRetry — resilient fetch wrapper with exponential backoff.
 *
 * Retries transient failures (network errors, 5xx, timeouts) automatically.
 * Never throws — always returns either the result or the fallback value.
 *
 * Retry schedule (default):
 *   Attempt 1: immediate
 *   Attempt 2: 300ms delay
 *   Attempt 3: 800ms delay
 *   Attempt 4: 1500ms delay
 */

import { API_BASE_URL } from "@/lib/config";

export interface RetryOptions {
  /** Number of retry attempts after the first failure (default: 2) */
  retries?: number;
  /** Base delay in ms for exponential backoff (default: 300) */
  baseDelayMs?: number;
  /** Request timeout in ms (default: 10000) */
  timeoutMs?: number;
  /** Label for logging (optional) */
  label?: string;
}

const DEFAULT_RETRIES = 2;
const DEFAULT_BASE_DELAY = 300;
const DEFAULT_TIMEOUT = 10000;

/** Delays that grow exponentially: 300 → 800 → 1500 */
function backoffDelay(attempt: number, baseMs: number): number {
  const delays = [baseMs, baseMs * 2.5, baseMs * 5];
  return delays[Math.min(attempt, delays.length - 1)];
}

/** Returns true for errors worth retrying (transient) */
function isRetryable(err: unknown): boolean {
  if (!err) return false;
  const msg = String((err as any).message ?? "").toLowerCase();
  // Network errors, timeouts, and 5xx are retryable
  return (
    msg.includes("network") ||
    msg.includes("timeout") ||
    msg.includes("abort") ||
    msg.includes("failed to fetch") ||
    msg.includes("load failed") ||
    msg.includes("502") ||
    msg.includes("503") ||
    msg.includes("504")
  );
}

/**
 * Fetch a JSON endpoint with automatic retry and exponential backoff.
 * Returns `fallback` on all failures — never throws.
 */
export async function fetchWithRetry<T>(
  endpoint: string,
  options: RequestInit = {},
  fallback: T,
  retryOptions: RetryOptions = {}
): Promise<T> {
  const {
    retries = DEFAULT_RETRIES,
    baseDelayMs = DEFAULT_BASE_DELAY,
    timeoutMs = DEFAULT_TIMEOUT,
    label = endpoint,
  } = retryOptions;

  const maxAttempts = retries + 1;

  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
      const url = `${API_BASE_URL}${endpoint}`;
      const res = await fetch(url, {
        ...options,
        signal: controller.signal,
      });

      clearTimeout(timer);

      if (!res.ok) {
        // 4xx errors are not retryable (client error)
        if (res.status >= 400 && res.status < 500) {
          console.warn(
            `[fetchWithRetry] ${label} → ${res.status} (not retrying)`
          );
          return fallback;
        }
        // 5xx — retryable
        throw new Error(`HTTP ${res.status}`);
      }

      try {
        return (await res.json()) as T;
      } catch {
        return fallback;
      }
    } catch (err) {
      clearTimeout(timer);

      const isLast = attempt === maxAttempts - 1;
      const retryable = isRetryable(err);

      if (isLast || !retryable) {
        console.error(
          `[fetchWithRetry] ${label} failed after ${attempt + 1} attempt(s):`,
          (err as any)?.message ?? err
        );
        return fallback;
      }

      const delay = backoffDelay(attempt, baseDelayMs);
      console.warn(
        `[fetchWithRetry] ${label} attempt ${attempt + 1} failed, retrying in ${delay}ms…`
      );
      await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }

  return fallback;
}

/**
 * POST variant with retry — for mutation endpoints.
 */
export async function postWithRetry<T>(
  endpoint: string,
  body: unknown,
  fallback: T,
  retryOptions: RetryOptions = {}
): Promise<T> {
  return fetchWithRetry<T>(
    endpoint,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    },
    fallback,
    retryOptions
  );
}
