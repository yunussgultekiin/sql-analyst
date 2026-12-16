"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { describeFailure, type ErrorText } from "./errors";

export type Loaded<T> = { data: T | null; error: ErrorText | null; retry: () => void };

type Outcome<T> = { runKey: string; data: T | null; error: ErrorText | null };

export function useLoad<T>(key: string | null, load: () => Promise<T>): Loaded<T> {
  const [attempt, setAttempt] = useState(0);
  const [outcome, setOutcome] = useState<Outcome<T> | null>(null);
  const runKey = key === null ? null : `${key}#${attempt}`;
  const runLoad = useEffectEvent(load);

  useEffect(() => {
    if (runKey === null) return;
    let isCancelled = false;
    runLoad()
      .then((data) => !isCancelled && setOutcome({ runKey, data, error: null }))
      .catch((failure) => !isCancelled && setOutcome({ runKey, data: null, error: describeFailure(failure) }));
    return () => {
      isCancelled = true;
    };
  }, [runKey]);

  const current = outcome?.runKey === runKey ? outcome : null;
  return { data: current?.data ?? null, error: current?.error ?? null, retry: () => setAttempt((count) => count + 1) };
}
