export type ProviderUsage = {
  requests: number;
  tokens: number;
  daily_requests: number | null;
  daily_tokens: number | null;
};

const WARN_AT = 0.8;

const isNear = (used: number, limit: number | null) => limit !== null && used >= limit * WARN_AT;

/** True when any provider has used 80% or more of its daily request or token limit. */
export function nearDailyLimit(providers: ProviderUsage[]): boolean {
  return providers.some((p) => isNear(p.requests, p.daily_requests) || isNear(p.tokens, p.daily_tokens));
}
