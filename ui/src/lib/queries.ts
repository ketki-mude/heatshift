import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  getJson,
  type Forecast,
  type HourlyRow,
  type Meta,
  type Rows,
  type Sensitivity,
  type WhatIf,
} from "./api";

// Results are static for a deployment, so nothing goes stale while the page is open.
const STATIC = { staleTime: Infinity, gcTime: 30 * 60 * 1000 } as const;

export const useMeta = () =>
  useQuery({ queryKey: ["meta"], queryFn: () => getJson<Meta>("/meta"), ...STATIC });

export const useWhatIf = (siteId: string | undefined, price: number | undefined) =>
  useQuery({
    queryKey: ["whatif", siteId, price],
    queryFn: () => getJson<WhatIf>("/whatif", { site_id: siteId, carbon_price: price }),
    enabled: siteId !== undefined && price !== undefined,
    placeholderData: keepPreviousData,
    ...STATIC,
  });

export const useCarbonSweep = (siteId: string | undefined) =>
  useQuery({
    queryKey: ["carbon-sweep", siteId],
    queryFn: () => getJson<Rows>("/carbon-sweep", { site_id: siteId }),
    enabled: siteId !== undefined,
    placeholderData: keepPreviousData,
    ...STATIC,
  });

export const useHourly = (runId: string | null | undefined) =>
  useQuery({
    queryKey: ["hourly", runId],
    queryFn: () =>
      getJson<Rows<HourlyRow>>("/hourly", {
        run_id: runId ?? undefined,
        policy: ["baseline", "joint"],
      }),
    enabled: !!runId,
    placeholderData: keepPreviousData,
    ...STATIC,
  });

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
