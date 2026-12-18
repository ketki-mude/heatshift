import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import { META, whatIf } from "./test/fixtures";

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

function api(url: URL): unknown {
  const p = url.searchParams;
  switch (url.pathname) {
    case "/api/meta":
      return META;
    case "/api/whatif":
      return whatIf(p.get("site_id") ?? "", Number(p.get("carbon_price")));
    case "/api/sensitivity":
      return { ...empty, default: [], runs: {} };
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

beforeEach(() => window.history.replaceState(null, "", "/"));
afterEach(() => vi.unstubAllGlobals());

describe("dashboard", () => {
  it("shows the served values and the labels the results carry", async () => {
    mockApi(api);
    renderApp();
    expect(await screen.findByText("−10.0%")).toBeInTheDocument(); // alpha at $0
    expect(screen.getByText("PROVISIONAL")).toBeInTheDocument();
    expect(screen.getByText("SIMULATED")).toBeInTheDocument();
  });

  it("asks the API for the chosen carbon price and shows its result", async () => {
    const calls = mockApi(api);
    renderApp();
    await screen.findByText("−10.0%");
    const slider = screen.getByRole("slider", { name: "Carbon price" });
    slider.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(await screen.findByText("−15.0%")).toBeInTheDocument(); // alpha at $50
    expect(
      calls.some(
        (u) => u.pathname === "/api/whatif" && u.searchParams.get("carbon_price") === "50",
      ),
    ).toBe(true);
    expect(window.location.search).toContain("carbon=50");
  });

  it("switches site", async () => {
    mockApi(api);
    renderApp();
    await screen.findByText("−10.0%");
    await userEvent.click(screen.getByRole("radio", { name: "Beta City" }));
    expect(await screen.findByText("−20.0%")).toBeInTheDocument();
  });

  it("opens on the view in the URL, ignoring prices that were not simulated", async () => {
    window.history.replaceState(null, "", "/?site=beta&carbon=60");
    const calls = mockApi(api);
    renderApp();
    expect(await screen.findByText("−20.0%")).toBeInTheDocument(); // beta at $0
    expect(calls.every((u) => u.searchParams.get("carbon_price") !== "60")).toBe(true);
  });

  it("says so when the API cannot be reached", async () => {
    mockApi(() => new Response(JSON.stringify({ detail: "down" }), { status: 503 }));
    renderApp();
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("down"));
  });
});
