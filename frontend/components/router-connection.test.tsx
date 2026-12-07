import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RouterConnection } from "./router-connection";

afterEach(() => vi.unstubAllGlobals());

it("selects a discovered address and renders authenticated read-only data", async () => {
  const fetchMock = vi.fn(async (url: string) => ({
    ok: true,
    json: async () => url.endsWith("neighbors")
      ? { routers: [{ identity: "Lab router", address: "192.0.2.1", mac: "00:11:22:33:44:55" }] }
      : { identity: { name: "Verified lab" }, servers: [{ name: "hotspot" }] },
  }));
  vi.stubGlobal("fetch", fetchMock);
  render(<RouterConnection>Demo dashboard</RouterConnection>);
  expect(screen.getByRole("heading", { name: "Router Connection" })).toBeVisible();
  fireEvent.click(await screen.findByRole("button", { name: /Lab router/ }));
  expect(screen.getByLabelText("Connect To")).toHaveValue("192.0.2.1");
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "reader" } });
  fireEvent.click(screen.getByRole("button", { name: "Test Connection" }));
  expect(await screen.findByText(/Verified lab/)).toBeVisible();
  expect(screen.queryByText("Demo dashboard")).toBeNull();
});

it("allows manual connection after discovery fails and displays the TLS remedy", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("neighbors")) throw new Error("UDP unavailable");
    return { ok: false, json: async () => ({ detail: "Import the trusted CA." }) };
  }));
  render(<RouterConnection>Demo dashboard</RouterConnection>);
  expect(await screen.findByText(/Enter an address manually/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Connect To"), { target: { value: "192.0.2.1" } });
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "reader" } });
  fireEvent.click(screen.getByRole("button", { name: /^Connect$/ }));
  expect(await screen.findByText("Import the trusted CA.")).toBeVisible();
});
