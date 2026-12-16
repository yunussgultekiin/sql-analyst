import { formatDuration, formatNumber, plural } from "@/lib/format";
import ui from "./ui.module.css";

type Validation = { rule_code: string; passed: boolean; message: string };

export function ValidationList({ validations, className }: { validations: Validation[]; className: string }) {
  return (
    <ul className={className} aria-label="Checks">
      {validations.map((validation) => (
        <li key={validation.rule_code}>{validation.passed ? "✓" : "✗"} {validation.message}</li>
      ))}
    </ul>
  );
}

type Usage = {
  model: string;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  attempts?: number;
  latency_ms?: number | null;
};

export function UsageLine({ usage }: { usage: Usage }) {
  const parts = [
    usage.model,
    `${formatNumber(usage.prompt_tokens)} prompt tokens`,
    `${formatNumber(usage.completion_tokens)} answer tokens`
  ];
  if (usage.attempts !== undefined) parts.push(plural(usage.attempts, "attempt"));
  if (usage.latency_ms !== undefined) parts.push(formatDuration(usage.latency_ms));
  return <span className={ui.hint}>{parts.join(" · ")}</span>;
}
