import { keepPreviousData, useQueries, useQuery } from "@tanstack/react-query";
import {
  getJson,
  HOURLY_POLICIES,
  type Forecast,
  type HourlyRow,
  type Meta,
  type Rows,
  type Sensitivity,
} from "./api";

// Results are static for a deployment, so nothing goes stale while the page is open.
const STATIC = { staleTime: Infinity, gcTime: 30 * 60 * 1000 } as const;

export const useMeta = () =>
  useQuery({ queryKey: ["meta"], queryFn: () => getJson<Meta>("/meta"), ...STATIC });

/** The carbon-price sweep at every site (one small request; the story's default runs are in it). */
export const useCarbonSweepAll = () =>
  useQuery({
    queryKey: ["carbon-sweep", "all"],
    queryFn: () => getJson<Rows>("/carbon-sweep"),
    ...STATIC,
  });

const hourlyQuery = (runId: string | null | undefined) => ({
  queryKey: ["hourly", runId],
  queryFn: () =>
    getJson<Rows<HourlyRow>>("/hourly", {
      run_id: runId ?? undefined,
      policy: [...HOURLY_POLICIES],
    }),
  enabled: !!runId,
  ...STATIC,
});

export const useHourly = (runId: string | null | undefined) =>
  useQuery({ ...hourlyQuery(runId), placeholderData: keepPreviousData });

/** Hourly baseline and HeatShift rows for several runs, keyed by run id. */
export function useHourlyMany(runIds: string[]): Map<string, Rows<HourlyRow>> {
  return useQueries({
    queries: runIds.map((id) => hourlyQuery(id)),
    combine: (results) => {
      const out = new Map<string, Rows<HourlyRow>>();
      results.forEach((r, i) => {
        const id = runIds[i];
        if (r.data && id) out.set(id, r.data);
      });
      return out;
    },
  });
}

export const useGrid = (siteId: string | undefined, load: number, batchShare: number) =>
  useQuery({
    queryKey: ["grid", siteId, load, batchShare],
    queryFn: () =>
      getJson<Rows>("/summary", {
        run_group: "grid",
        site_id: siteId,
        load,
        batch_share: batchShare,
      }),
    enabled: siteId !== undefined,
    placeholderData: keepPreviousData,
    ...STATIC,
  });

export const useSensitivity = () =>
  useQuery({
    queryKey: ["sensitivity"],
    queryFn: () => getJson<Sensitivity>("/sensitivity"),
    ...STATIC,
  });

export const useForecast = (enabled: boolean) =>
  useQuery({
    queryKey: ["forecast"],
    queryFn: () => getJson<Forecast>("/forecast"),
    enabled,
    ...STATIC,
  });
