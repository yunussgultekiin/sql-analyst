"use client";

import Editor, { loader, type OnMount } from "@monaco-editor/react";
import * as monaco from "monaco-editor/editor/editor.api.js";
import "monaco-editor/features/register.all.js";
import "monaco-editor/languages/definitions/sql/register.js";

const EDITOR_HEIGHT = "100%";
const EDITOR_FONT_SIZE = 14;

window.MonacoEnvironment = {
  getWorker: () => new Worker(new URL("monaco-editor/editor/editor.worker.js", import.meta.url), { type: "module" })
};
loader.config({ monaco });

type Props = { value: string; onChange: (value: string) => void; onMount: OnMount };

export default function SqlEditor({ value, onChange, onMount }: Props) {
  return (
    <Editor
      height={EDITOR_HEIGHT}
      language="sql"
      theme="vs"
      value={value}
      onChange={(next) => onChange(next ?? "")}
      onMount={onMount}
      options={{
        ariaLabel: "SQL",
        automaticLayout: true,
        fontSize: EDITOR_FONT_SIZE,
        minimap: { enabled: false },
        placeholder: "SELECT …",
        scrollBeyondLastLine: false,
        wordWrap: "on"
      }}
    />
  );
}
