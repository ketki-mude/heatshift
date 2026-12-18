import { render, screen } from "@testing-library/react";
import type { ResultLabel } from "@/lib/api";
import { LabelBanner, Stamp } from "./LabelBanner";

const simulated: ResultLabel = {
  kind: "simulated",
  short: "SIMULATED",
  text: "SIMULATED: not measurements of a real data center.",
};
const provisional: ResultLabel = {
  kind: "provisional",
  short: "PROVISIONAL",
  text: "PROVISIONAL: power-cap results rest on a placeholder GPU profile (p).",
  profiles: ["placeholder_p0.4"],
};

describe("labels come from the API, never from the component", () => {
  it("shows PROVISIONAL with the placeholder profile when the results carry it", () => {
    render(<LabelBanner labels={[simulated, provisional]} />);
    expect(screen.getByText("SIMULATED")).toBeInTheDocument();
    expect(screen.getByText("PROVISIONAL")).toBeInTheDocument();
    expect(screen.getByText(/placeholder_p0\.4/)).toBeInTheDocument();
  });

  it("drops PROVISIONAL when the results do not carry it (measured profile)", () => {
    render(<LabelBanner labels={[simulated]} />);
    expect(screen.queryByText("PROVISIONAL")).not.toBeInTheDocument();
    expect(screen.getByText("SIMULATED")).toBeInTheDocument();
  });

  it("stamps a chart with the labels of its own rows", () => {
    render(<Stamp labels={[simulated, provisional]} />);
    expect(
      screen.getByText(/SIMULATED: not measurements.*PROVISIONAL: power-cap/),
    ).toBeInTheDocument();
  });
});
