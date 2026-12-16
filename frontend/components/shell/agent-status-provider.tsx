"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type AgentStatus } from "@/lib/api";

const POLL_MS = 30_000;
const UNAVAILABLE: AgentStatus = { available: false, model: null };

const AgentStatusContext = createContext<AgentStatus | null>(null);

export function AgentStatusProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AgentStatus | null>(null);

  useEffect(() => {
    let isCancelled = false;
    const check = async () => {
      if (document.hidden) return;
      const loaded = await api.agentStatus().catch(() => UNAVAILABLE);
      if (!isCancelled) setStatus(loaded);
    };
    void check();
    const timer = setInterval(() => void check(), POLL_MS);
    document.addEventListener("visibilitychange", check);
    return () => {
      isCancelled = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, []);

  return <AgentStatusContext.Provider value={status}>{children}</AgentStatusContext.Provider>;
}

export function useAgentStatus(): AgentStatus | null {
  return useContext(AgentStatusContext);
}
