import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { CarbonPriceControl } from "./CarbonPriceControl";

const PRICES = [0, 10, 25, 50, 100, 190, 300];

function Harness({ onChange }: { onChange: (p: number) => void }) {
  const [price, setPrice] = useState(0);
  return (
    <CarbonPriceControl
      prices={PRICES}
      value={price}
      onChange={(p) => {
        setPrice(p);
        onChange(p);
      }}
    />
  );
}

describe("carbon-price what-if control", () => {
  it("moves only between simulated prices", async () => {
    const seen: number[] = [];
    render(<Harness onChange={(p) => seen.push(p)} />);
    const slider = screen.getByRole("slider", { name: "Carbon price" });
    slider.focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}{ArrowRight}{End}");
    expect(seen).toEqual([10, 25, 50, 300]);
    expect(seen.every((p) => PRICES.includes(p))).toBe(true);
    expect(slider).toHaveAttribute("aria-valuetext", "$300/t CO2");
  });

  it("shows the selected price", () => {
    render(<CarbonPriceControl prices={PRICES} value={190} onChange={() => {}} />);
    expect(screen.getByText("$190/t CO₂")).toBeInTheDocument();
  });
});
