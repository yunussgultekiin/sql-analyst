"use client";

import type { ReactNode } from "react";
import styles from "./table-picker.module.css";
import ui from "./ui.module.css";

type Choice = "current" | "pressed";

function choiceAttributes(marksChoiceAs: Choice, isOn: boolean) {
  if (marksChoiceAs === "pressed") return { "aria-pressed": isOn };
  return { "aria-current": isOn ? ("true" as const) : undefined };
}

type Props<T> = {
  className: string;
  searchLabel: string;
  search: string;
  onSearch: (text: string) => void;
  total: number;
  tables: T[];
  keyOf: (table: T) => string;
  isChosen: (table: T) => boolean;
  marksChoiceAs: Choice;
  onChoose: (table: T) => void;
  children: (table: T) => ReactNode;
};

export function TablePicker<T>({ className, searchLabel, search, onSearch, total, tables, ...list }: Props<T>) {
  const count = search.trim() ? `${tables.length} of ${total} tables` : `${total} tables`;

  return (
    <section className={`${ui.card} ${className}`} aria-label="Tables">
      <input
        type="search"
        className={ui.input}
        placeholder="Search tables or columns"
        aria-label={searchLabel}
        value={search}
        onChange={(event) => onSearch(event.target.value)}
      />
      <span className={ui.hint} role="status">{count}</span>
      <ul className={ui.plainList}>
        {tables.map((table) => (
          <li key={list.keyOf(table)}>
            <button
              className={styles.tableButton}
              {...choiceAttributes(list.marksChoiceAs, list.isChosen(table))}
              onClick={() => list.onChoose(table)}
            >
              {list.children(table)}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
