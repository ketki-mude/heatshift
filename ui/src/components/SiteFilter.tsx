import type { Site } from "@/lib/api";
import { ToggleGroup, ToggleGroupItem } from "./ui/toggle-group";

interface Props {
  sites: Site[];
  value: string;
  onChange: (siteId: string) => void;
}

export function SiteFilter({ sites, value, onChange }: Props) {
  return (
    <div className="flex flex-col gap-1.5">
      <span id="site-label" className="text-xs font-medium text-ink-2">
        Site
      </span>
      <ToggleGroup
        type="single"
        aria-labelledby="site-label"
        value={value}
        onValueChange={(v) => v && onChange(v)}
      >
        {sites.map((s) => (
          <ToggleGroupItem key={s.site_id} value={s.site_id} title={`${s.name}: ${s.climate}`}>
            {s.name}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  );
}
