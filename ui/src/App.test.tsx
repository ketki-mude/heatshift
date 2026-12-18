import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { HEADLINE } from "./lib/story";
import { carbonSweep, hourly, META, summaryRows } from "./test/fixtures";

type Handler = (url: URL) => unknown;

function mockApi(handler: Handler) {
  const calls: URL[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://test");
      calls.push(url);
      const body = handler(url);
      if (body instanceof Response) return body;
      return new Response(JSON.stringify(body), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

const empty = { rows: [], labels: [], count: 0 };

const sensitivity = { ...empty, default: [], runs: {} };
const grid = (site: string, share: number) => {
  const rows = summaryRows(site, 0, share, "grid");
  return { rows, labels: [], count: rows.length };
};

/** The static export (public/data), which the dashboard reads by default (D66). */
function files(url: URL): unknown {
  const path = url.pathname;
  const gridFile = /^\/data\/grid\/(\w+)_([\d.]+)_([\d.]+)\.json$/.exec(path);
  if (gridFile) return grid(gridFile[1] ?? "", Number(gridFile[3]));
  if (path.startsWith("/data/hourly/")) return hourly();
  const body = {
    "/data/meta.json": META,
    "/data/carbon-sweep.json": carbonSweep(),
    "/data/sensitivity.json": sensitivity,
  }[path];
  return body ?? new Response("<!doctype html>", { status: 404, statusText: "Not Found" });
}

/** The live API, used when VITE_API_URL is set at build time. */
function api(url: URL): unknown {
  const p = url.searchParams;
  switch (url.pathname) {
    case "/api/meta":
      return META;
    case "/api/carbon-sweep":
      return carbonSweep();
    case "/api/hourly":
      return hourly();
    case "/api/summary":
      return grid(p.get("site_id") ?? "", Number(p.get("batch_share")));
    case "/api/sensitivity":
      return sensitivity;
    default:
      return empty;
  }
}

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

const hero = () => screen.getByRole("region", { name: HEADLINE });
const tryIt = () => screen.getByRole("region", { name: "Try it yourself" });

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("story page", () => {
  it("shows the served results and the labels they carry", async () => {
    mockApi(files);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    expect(within(hero()).getByText("−10.0%")).toBeInTheDocument(); // alpha, default run
    expect(within(hero()).getByText("4,000 litres instead of 5,000 this week")).toBeInTheDocument();
    expect(screen.getByText("PROVISIONAL")).toBeInTheDocument();
    expect(screen.getByText("SIMULATED")).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toHaveTextContent(
      "Simulated results · estimated GPU data until a real GPU is measured",
    );
  });

  it("switches site from the top of the page and from the city cards", async () => {
    mockApi(files);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    await userEvent.click(within(hero()).getByRole("radio", { name: "Beta City" }));
    expect(within(hero()).getByText("−20.0%")).toBeInTheDocument();
    expect(window.location.search).toContain("site=beta");
    await userEvent.click(screen.getByRole("button", { name: "Alpha Town" }));
    expect(within(hero()).getByText("−10.0%")).toBeInTheDocument();
  });

  it("tells the day hour by hour from the served hours", async () => {
    mockApi(files);
    renderApp();
    // The hotter day opens at its hottest hour, when HeatShift holds the waiting work.
    expect(
      await screen.findByRole("heading", {
        name: "Watch one day: HeatShift moves work away from the hottest hours",
      }),
    ).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Tue 16 (hottest)" })).toBeChecked();
    expect(screen.getByText("Holding jobs that can wait, GPUs at 200 W")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Coolest hour: 3 AM/ }));
    expect(screen.getByText("Running jobs that can wait, GPUs at 200 W")).toBeInTheDocument();
    const slider = screen.getByRole("slider", { name: "Hour of day" });
    expect(slider).toHaveAttribute("aria-valuetext", "3 AM");
  });

  it("loads only simulated combinations in Try it yourself", async () => {
    const calls = mockApi(files);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    await userEvent.click(within(tryIt()).getByRole("radio", { name: "$50 per tonne" }));
    expect(within(tryIt()).getByText("−15.0%")).toBeInTheDocument(); // alpha at $50
    expect(window.location.search).toContain("carbon=50");
    // A carbon price was simulated only at the default flexible share.
    expect(within(tryIt()).getByRole("radio", { name: "55% of the work" })).toBeDisabled();

    await userEvent.click(within(tryIt()).getByRole("radio", { name: "No price" }));
    await userEvent.click(within(tryIt()).getByRole("radio", { name: "55% of the work" }));
    expect(await within(tryIt()).findByText("−30.0%")).toBeInTheDocument(); // alpha, 55%
    expect(within(tryIt()).getByRole("radio", { name: "$50 per tonne" })).toBeDisabled();
    expect(calls.some((u) => u.pathname === "/data/grid/alpha_0.8_0.55.json")).toBe(true);
  });

  it("opens on the view in the URL, ignoring combinations that were not simulated", async () => {
    window.history.replaceState(null, "", "/?site=beta&carbon=50&share=0.55");
    mockApi(files);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    expect(within(hero()).getByText("−20.0%")).toBeInTheDocument();
    expect(within(tryIt()).getByRole("radio", { name: "No price" })).toBeChecked();
    expect(await within(tryIt()).findByText("−40.0%")).toBeInTheDocument(); // beta, 55%, $0
  });

  it("loads an expert chart only when its section is opened", async () => {
    mockApi(files);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    expect(screen.queryByText("Every policy against the baseline")).not.toBeInTheDocument();
    await userEvent.click(screen.getByText("Every approach against a normal data center"));
    expect(await screen.findByText("Every policy against the baseline")).toBeInTheDocument();
  });

  it("calls the API instead of the static files when VITE_API_URL is set", async () => {
    vi.stubEnv("VITE_API_URL", "https://api.example.org");
    const calls = mockApi(api);
    renderApp();
    await screen.findByRole("heading", { level: 1, name: HEADLINE });
    expect(within(hero()).getByText("−10.0%")).toBeInTheDocument();
    expect(calls.map((u) => u.origin)).not.toContain("http://test");
    expect(calls.map((u) => u.pathname)).toContain("/api/meta");
  });

  it("names the missing file when the static data is not there", async () => {
    mockApi(() => new Response("<!doctype html>", { status: 404, statusText: "Not Found" }));
    renderApp();
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Not Found (/data/meta.json)"),
    );
  });

  it("says so when the API cannot be reached", async () => {
    vi.stubEnv("VITE_API_URL", "/");
    mockApi(() => new Response(JSON.stringify({ detail: "down" }), { status: 503 }));
    renderApp();
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("down"));
  });
});
