"use client";

import { useEffect, useRef, useState } from "react";
import { api, type Connection } from "@/lib/api";
import { describeFailure, type ErrorText } from "@/lib/errors";
import { ErrorCard } from "@/components/ui/ui";
import styles from "./delete-dialog.module.css";
import ui from "@/components/ui/ui.module.css";

type Props = { connection: Connection; onClose: () => void; onDeleted: () => Promise<void> };

export function DeleteDialog({ connection, onClose, onDeleted }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState<ErrorText | null>(null);

  useEffect(() => dialog.current?.showModal(), []);

  async function remove() {
    setIsDeleting(true);
    setError(null);
    try {
      await api.deleteConnection(connection.connection_id);
      await onDeleted();
    } catch (failure) {
      setError(describeFailure(failure));
      setIsDeleting(false);
    }
  }

  return (
    <dialog ref={dialog} className={styles.dialog} aria-labelledby="delete-title" onClose={onClose}>
      <h2 id="delete-title" className={ui.heading}>Delete “{connection.name}”?</h2>
      <p>Its query history and saved examples are deleted too. The database itself is not changed.</p>
      {error && <ErrorCard error={error} />}
      <div className={styles.actions}>
        <button className={ui.ghost} onClick={() => dialog.current?.close()}>Cancel</button>
        <button className={ui.danger} disabled={isDeleting} onClick={() => void remove()}>
          {isDeleting ? "Deleting…" : "Delete connection"}
        </button>
      </div>
    </dialog>
  );
}
