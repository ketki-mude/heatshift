import { pick, readSelection } from "./selection";

describe("selection", () => {
  it("reads site, carbon price and flexible share from the query string", () => {
    expect(readSelection("?site=phoenix&carbon=50&share=0.55")).toEqual({
      site: "phoenix",
      carbon: 50,
      share: 0.55,
    });
    expect(readSelection("?carbon=abc")).toEqual({
      site: undefined,
      carbon: undefined,
      share: undefined,
    });
  });
  it("only accepts values that exist", () => {
    expect(pick(60, [0, 50, 100], 0)).toBe(0);
    expect(pick(50, [0, 50, 100], 0)).toBe(50);
    expect(pick("mars", ["phoenix"], "phoenix")).toBe("phoenix");
  });
});
