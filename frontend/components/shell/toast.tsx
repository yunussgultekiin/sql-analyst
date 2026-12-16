"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import styles from "./toast.module.css";

const VISIBLE_MS = 4000;

const ToastContext = createContext<(message: string) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ message: string } | null>(null);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [toast]);

  const show = useCallback((message: string) => setToast({ message }), []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div role="status" className={styles.region}>{toast && <div className={styles.toast}>{toast.message}</div>}</div>
    </ToastContext.Provider>
  );
}

export function useToast(): (message: string) => void {
  return useContext(ToastContext);
}
