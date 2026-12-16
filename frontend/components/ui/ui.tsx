import type { ReactNode } from "react";
import type { ErrorText } from "@/lib/errors";
import styles from "./ui.module.css";

type FieldProps = { id: string; label: string; hint?: string; error?: string; children: ReactNode };

export function Field({ id, label, hint, error, children }: FieldProps) {
  return (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={id}>{label}</label>
      {children}
      <span id={`${id}-note`} className={error ? styles.fieldError : styles.hint}>{error ?? hint}</span>
    </div>
  );
}

export function focusOnMount(element: HTMLElement | null) {
  element?.focus();
}

export function Chevron({ isOpen }: { isOpen: boolean }) {
  return <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span>;
}

type RetryProps = { onRetry: () => void; disabled?: boolean };

export function RetryButton({ onRetry, disabled }: RetryProps) {
  return <button className={styles.ghost} disabled={disabled} onClick={onRetry}>Try again</button>;
}

type ErrorCardProps = { error: ErrorText; onRetry?: () => void; isRetryDisabled?: boolean };

export function ErrorCard({ error, onRetry, isRetryDisabled }: ErrorCardProps) {
  return (
    <div role="alert" className={styles.errorCard}>
      <strong>{error.title}</strong>
      {error.action && <span>{error.action}</span>}
      {error.details && (
        <details>
          <summary>Technical details</summary>
          <pre>{error.details}</pre>
        </details>
      )}
      {onRetry && <RetryButton onRetry={onRetry} disabled={isRetryDisabled} />}
    </div>
  );
}
