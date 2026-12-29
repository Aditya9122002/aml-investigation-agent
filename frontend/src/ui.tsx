import { type ReactNode, useCallback, useEffect, useState } from "react";
import { ApiError, api, RULE_NAMES } from "./api";

export function useData<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(async () => {
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    void load();
  }, [load]);
  return { data, error, load, setData };
}

export function Problem({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  return (
    <div className="problem" role="alert">
      <p>{children}</p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Loading() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 8000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p className="quiet loading" role="status">
      {slow ? "Still loading. The database may be waking up, which can take a minute." : "Loading…"}
    </p>
  );
}

/** Every page: a coloured band with the title, then the content. */
export const Page = ({ band, lift = false, children }: { band: ReactNode; lift?: boolean; children: ReactNode }) => (
  <>
    <div className={lift ? "band lifted" : "band"}>
      <header>{band}</header>
    </div>
    <main className={lift ? "lift" : undefined}>{children}</main>
  </>
);

/** Small drawings of the three alert types: lines that join, split, or pass through. */
const DRAWINGS: Record<string, string> = {
  FAN_IN: "M2 3C12 3 14 10 22 10M2 10H22M2 17C12 17 14 10 22 10",
  FAN_OUT: "M10 10C18 10 20 3 30 3M10 10H30M10 10C18 10 20 17 30 17",
  PASS_THROUGH: "M2 10H30M24 5l6 5-6 5",
};
const DOTS: Record<string, number> = { FAN_IN: 25, FAN_OUT: 7, PASS_THROUGH: 14 };

export const Pattern = ({ rules }: { rules: string[] }) => (
  <span className="pattern">
    {rules.map((rule) => (
      <svg key={rule} viewBox="0 0 32 20" role="img" aria-label={RULE_NAMES[rule] ?? rule}>
        <title>{RULE_NAMES[rule] ?? rule}</title>
        <path d={DRAWINGS[rule]} />
        <circle cx={DOTS[rule]} cy="10" r="3.6" />
      </svg>
    ))}
  </span>
);
