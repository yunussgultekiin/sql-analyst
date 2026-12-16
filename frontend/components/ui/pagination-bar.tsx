import { ELLIPSIS, visiblePages } from "@/lib/pagination";
import styles from "./pagination-bar.module.css";

type Props = { page: number; pageCount: number; summary: string; onChange: (page: number) => void };

export function PaginationBar({ page, pageCount, summary, onChange }: Props) {
  return (
    <div className={styles.bar}>
      <span className={styles.summary}>{summary}</span>
      <div className={styles.pages}>
        {visiblePages(page, pageCount).map((item, index) =>
          item === ELLIPSIS ? (
            <span key={`gap-${index}`} className={styles.gap}>{ELLIPSIS}</span>
          ) : (
            <button
              key={item}
              className={item === page ? styles.current : styles.page}
              aria-current={item === page ? "page" : undefined}
              onClick={() => onChange(item)}
            >
              {item}
            </button>
          )
        )}
      </div>
    </div>
  );
}
