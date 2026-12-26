import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { applyPreferences, defaults, date, tr } from "@/lib/locale";
import { RouterConnection } from "./router-connection";
import { NetworkPanel } from "./network-panel";

afterEach(()=>{ vi.unstubAllGlobals(); applyPreferences({...defaults,language:"en"}); });
it("starts the Persian guide and switches direction and calendar", async ()=>{
  vi.stubGlobal("desktopNetwork",{run:vi.fn(async()=>({...defaults,language:"fa",setup:false}))});
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({routers:[]})})));
  render(<RouterConnection>Demo</RouterConnection>);
  expect(await screen.findByRole("heading",{name:/خوش آمدید/})).toBeVisible();
  expect(document.documentElement.dir).toBe("rtl");
  expect(date("2025-03-22T12:00:00Z")).toContain("۱۴۰۴");
  fireEvent.click(screen.getByRole("button",{name:"تنظیمات"}));
  fireEvent.change(screen.getByLabelText(/زبان/),{target:{value:"en"}});
  expect(await screen.findByText("Calendar")).toBeVisible();
  expect(document.documentElement.dir).toBe("ltr");
  expect(tr("Username")).toBe("Username");
});

it("reports a port conflict without disclosing interface names or credentials",()=>{
  const run=vi.fn(async()=>true);
  vi.stubGlobal("desktopNetwork",{run});
  render(<NetworkPanel info={{rows:[],rule:false}} choose={vi.fn()} result="tls" refresh={vi.fn()} inspect stats={{bound:false,frozen:true,error:10048}}/>);
  expect(screen.getByRole("alert")).toHaveTextContent("5678");
  fireEvent.click(screen.getByRole("button",{name:/Copy diagnostics/}));
  expect(run.mock.calls[0]).toHaveLength(2);
  expect(JSON.stringify(run.mock.calls)).not.toMatch(/password|authorization|token/i);
});
