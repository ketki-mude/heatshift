import { useState, type ReactNode } from "react";
import type { ResultLabel } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Stamp } from "./LabelBanner";
import { Button } from "./ui/button";
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "./ui/card";

interface Props {
  title: string;
  description?: ReactNode;
  labels?: ResultLabel[];
  table?: ReactNode;
  controls?: ReactNode;
  fetching?: boolean;
  children: ReactNode;
  className?: string;
}

/** A chart with its title, optional controls, a table view and the labels of its rows. */
export function ChartCard({
  title,
  description,
  labels = [],
  table,
  controls,
  fetching = false,
  children,
  className,
}: Props) {
  const [showTable, setShowTable] = useState(false);
  return (
    <Card className={className} aria-busy={fetching}>
      <CardHeader>
        <div className="min-w-0 flex-1">
          <CardTitle>{title}</CardTitle>
          {description && <CardDescription>{description}</CardDescription>}
        </div>
        {table && (
          <Button
            size="sm"
            variant="ghost"
            aria-pressed={showTable}
            onClick={() => setShowTable((s) => !s)}
          >
            {showTable ? "Show chart" : "Show table"}
          </Button>
        )}
      </CardHeader>
      {controls && <div className="mb-3 flex flex-wrap gap-3">{controls}</div>}
      {/* Refetch keeps the frame: the previous render stays, dimmed. */}
      <div className={cn("transition-opacity", fetching && "opacity-60")}>
        {showTable ? table : children}
      </div>
      {labels.length > 0 && (
        <CardFooter>
          <Stamp labels={labels} />
        </CardFooter>
      )}
    </Card>
  );
}
