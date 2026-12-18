import { carbonPrice } from "@/lib/format";
import { Slider } from "./ui/slider";

interface Props {
  prices: number[];
  value: number;
  onChange: (price: number) => void;
}

/**
 * The carbon-price what-if control. It moves only between prices that were simulated (each is a
 * full simulated week), so nothing on screen is interpolated.
 */
export function CarbonPriceControl({ prices, value, onChange }: Props) {
  const index = Math.max(0, prices.indexOf(value));
  return (
    <div className="flex min-w-64 flex-1 flex-col gap-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-xs font-medium text-ink-2">Carbon price (what-if)</span>
        <output aria-live="polite" className="text-sm font-semibold text-ink tabular">
          {carbonPrice(value)} CO₂
        </output>
      </div>
      <Slider
        thumbLabel="Carbon price"
        valueText={`${carbonPrice(value)} CO2`}
        min={0}
        max={Math.max(0, prices.length - 1)}
        step={1}
        value={[index]}
        onValueChange={(v) => {
          const p = prices[v[0] ?? 0];
          if (p !== undefined && p !== value) onChange(p);
        }}
      />
      <div aria-hidden="true" className="flex justify-between text-[11px] text-ink-2 tabular">
        {prices.map((p) => (
          <span key={p}>${p}</span>
        ))}
      </div>
    </div>
  );
}
