import { describe, expect, it } from "vitest";

import { bytesToGigabytes, formatBytes, userFormToPayload } from "@/lib/format";

describe("traffic formatting", () => {
  it("formats byte values for operator-friendly display", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1_073_741_824)).toBe("1 GB");
    expect(formatBytes(1_610_612_736)).toBe("1.5 GB");
  });

  it("converts whole and decimal gigabytes into bytes", () => {
    expect(bytesToGigabytes(2.5)).toBe(2_684_354_560);
  });
});

describe("user form payloads", () => {
  const form = {
    displayName: "Ada Lovelace",
    username: "ada",
    password: "new secret",
    trafficLimitGb: "20",
    deviceLimit: "3",
    active: true,
  };

  it("maps create fields to the API contract", () => {
    expect(userFormToPayload(form, "create")).toEqual({
      display_name: "Ada Lovelace",
      mikrotik_username: "ada",
      password: "new secret",
      traffic_limit_bytes: 21_474_836_480,
      device_limit: 3,
      active: true,
    });
  });

  it("omits an empty password from update payloads", () => {
    expect(userFormToPayload({ ...form, password: "" }, "edit")).not.toHaveProperty(
      "password",
    );
  });
});
