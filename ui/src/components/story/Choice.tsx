import * as ToggleGroupPrimitive from "@radix-ui/react-toggle-group";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface ChoiceOption {
  value: string;
  label: ReactNode;
  disabled?: boolean;
  /** Shown on hover; say why an option is disabled. */
  title?: string;
}

interface Props {
  /** Accessible name of the group (id of a visible label, or a label string). */
  labelledBy?: string;
  label?: string;
  value: string;
  onChange: (value: string) => void;
  options: ChoiceOption[];
  className?: string;
}

/** A row of pill buttons, one selected (radio semantics, arrow keys move between them). */
export function Choice({ labelledBy, label, value, onChange, options, className }: Props) {
  return (
    <ToggleGroupPrimitive.Root
      type="single"
      aria-labelledby={labelledBy}
      aria-label={labelledBy ? undefined : label}
      value={value}
      onValueChange={(v) => v && onChange(v)}
      className={cn("flex flex-wrap gap-2", className)}
    >
      {options.map((o) => (
        <ToggleGroupPrimitive.Item
          key={o.value}
          value={o.value}
          disabled={o.disabled}
          title={o.title}
          className={cn(
            "min-h-9 rounded-full border border-border bg-surface px-4 py-1.5 text-sm font-medium text-ink transition-colors",
            "hover:border-ink-2 disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:border-border",
            "data-[state=on]:border-accent-fill data-[state=on]:bg-accent-wash data-[state=on]:font-semibold data-[state=on]:text-accent-ink",
          )}
        >
          {o.label}
        </ToggleGroupPrimitive.Item>
      ))}
    </ToggleGroupPrimitive.Root>
  );
}
