import * as SliderPrimitive from "@radix-ui/react-slider";
import type * as React from "react";
import { cn } from "@/lib/utils";

type Props = React.ComponentProps<typeof SliderPrimitive.Root> & {
  /** Accessible name and value text for the thumb (the element with role="slider"). */
  thumbLabel: string;
  valueText?: string;
};

export function Slider({ className, thumbLabel, valueText, ...props }: Props) {
  return (
    <SliderPrimitive.Root
      className={cn(
        "relative flex h-5 w-full touch-none items-center select-none data-[disabled]:opacity-50",
        className,
      )}
      {...props}
    >
      <SliderPrimitive.Track className="relative h-1.5 w-full grow overflow-hidden rounded-full bg-grid">
        <SliderPrimitive.Range className="absolute h-full bg-ink-2" />
      </SliderPrimitive.Track>
      <SliderPrimitive.Thumb
        aria-label={thumbLabel}
        aria-valuetext={valueText}
        className="block size-5 rounded-full border-2 border-ink bg-surface shadow-sm transition-transform hover:scale-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      />
    </SliderPrimitive.Root>
  );
}
