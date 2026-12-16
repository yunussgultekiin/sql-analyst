"use client";

import { useState, type InputHTMLAttributes } from "react";
import { ApiError, api, type Connection } from "@/lib/api";
import {
  SQLITE_CODE,
  findErrors,
  initialFields,
  shownPort,
  toSettings,
  type ConnectionFields,
  type FieldErrors
} from "./connection-fields";
import { describeFailure } from "@/lib/errors";
import { useConnections } from "./connection-provider";
import { connectedText, useConnectionTest } from "./use-connection-test";
import { ErrorCard, Field, focusOnMount } from "@/components/ui/ui";
import styles from "./connection-form.module.css";
import ui from "@/components/ui/ui.module.css";

const FORM_TITLE_ID = "connection-form-title";
const SQL_SERVER_CODE = "sqlserver";
const NAME_TAKEN = 409;
const USER_HINT = "Use a database user with SELECT permission only.";
const SHOWPLAN_HINT = " SQL Server also needs the SHOWPLAN permission.";
const SAVED_PASSWORD_HINT =
  "Leave empty to keep the saved password. Enter it again if you change the server, port or user.";

type Props = {
  connection: Connection | null;
  focusTitle: boolean;
  onSaved: (saved: Connection) => Promise<void>;
  onCancel?: () => void;
};

export function ConnectionForm({ connection, focusTitle, onSaved, onCancel }: Props) {
  const { databaseTypes: types } = useConnections();
  const [fields, setFields] = useState(() => initialFields(connection));
  const [isSaving, setIsSaving] = useState(false);
  const [errors, setErrors] = useState<FieldErrors>({});
  const { isTesting, failure, success, test, clear, fail } = useConnectionTest();
  const isBusy = isTesting || isSaving;
  const isFile = fields.database_type === SQLITE_CODE;
  const port = shownPort(fields, types);

  function clearResult() {
    setErrors({});
    clear();
  }

  function change(changes: Partial<ConnectionFields>) {
    setFields((current) => ({ ...current, ...changes }));
    clearResult();
  }

  function showErrors(found: FieldErrors): boolean {
    setErrors(found);
    const [first] = Object.keys(found);
    if (first) document.getElementById(first)?.focus();
    return first !== undefined;
  }

  function testFields() {
    clearResult();
    if (showErrors(findErrors(fields, port))) return;
    void test({ ...toSettings(fields, port), connection_id: connection?.connection_id });
  }

  async function save() {
    clearResult();
    const name = fields.name.trim();
    const nameErrors: FieldErrors = name ? {} : { name: "Enter a name." };
    if (showErrors({ ...nameErrors, ...findErrors(fields, port) })) return;
    setIsSaving(true);
    try {
      const body = { ...toSettings(fields, port), name };
      const saved = connection
        ? await api.updateConnection(connection.connection_id, body)
        : await api.createConnection(body);
      setFields(initialFields(saved));
      await onSaved(saved);
    } catch (error) {
      if (error instanceof ApiError && error.status === NAME_TAKEN) showErrors({ name: error.message });
      else fail(describeFailure(error));
    } finally {
      setIsSaving(false);
    }
  }

  function input(key: keyof ConnectionFields, props: InputHTMLAttributes<HTMLInputElement> = {}) {
    return (
      <input
        id={key}
        className={ui.input}
        value={fields[key] ?? ""}
        autoComplete="off"
        spellCheck={false}
        aria-invalid={Boolean(errors[key])}
        aria-describedby={`${key}-note`}
        onChange={(event) => change({ [key]: event.target.value })}
        {...props}
      />
    );
  }

  return (
    <form
      className={`${ui.card} ${styles.form}`}
      aria-labelledby={FORM_TITLE_ID}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <h2 ref={focusTitle ? focusOnMount : undefined} id={FORM_TITLE_ID} className={ui.heading} tabIndex={-1}>
        {connection ? `Edit ${connection.name}` : "New connection"}
      </h2>
      <Field id="database_type" label="Database type">
        <select
          id="database_type"
          className={ui.input}
          value={fields.database_type}
          onChange={(event) => change({ database_type: event.target.value, port: null })}
        >
          {types.map((item) => <option key={item.code} value={item.code}>{item.display_name}</option>)}
        </select>
      </Field>
      <Field id="name" label="Name" error={errors.name}>{input("name")}</Field>
      {!isFile && (
        <div className={styles.server}>
          <Field
            id="host"
            label="Server"
            error={errors.host}
            hint="For a database on this computer, use host.docker.internal."
          >
            {input("host")}
          </Field>
          <Field id="port" label="Port" error={errors.port}>
            {input("port", { value: port, inputMode: "numeric" })}
          </Field>
        </div>
      )}
      <Field
        id="database_name"
        label={isFile ? "File path" : "Database"}
        error={errors.database_name}
        hint={isFile ? "Full path of the file on the backend server." : undefined}
      >
        {input("database_name")}
      </Field>
      {!isFile && (
        <div className={styles.login}>
          <Field
            id="username"
            label="User"
            hint={fields.database_type === SQL_SERVER_CODE ? USER_HINT + SHOWPLAN_HINT : USER_HINT}
          >
            {input("username")}
          </Field>
          <Field id="password" label="Password" hint={connection?.has_password ? SAVED_PASSWORD_HINT : undefined}>
            {input("password", { type: "password", autoComplete: "new-password" })}
          </Field>
        </div>
      )}
      {failure && <ErrorCard error={failure} />}
      <div role="status" className={ui.textOk}>{connectedText(success)}</div>
      <div className={ui.row}>
        {onCancel && <button type="button" className={ui.ghost} disabled={isBusy} onClick={onCancel}>Cancel</button>}
        <button type="button" className={`${ui.ghost} ${styles.test}`} disabled={isBusy} onClick={testFields}>
          {isTesting ? "Testing…" : "Test connection"}
        </button>
        <button className={ui.button} disabled={isBusy}>{isSaving ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}
