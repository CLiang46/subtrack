import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, setToken } from "./api";
import { Kpi, Table, money } from "./ui";

afterEach(() => { vi.restoreAllMocks(); setToken(null); });

const res = (status: number, body: unknown = {}) =>
  Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));

describe("api client", () => {
  it("sends the bearer token", async () => {
    setToken("abc");
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(() => res(200, { ok: 1 }));
    await api("/x");
    expect((f.mock.calls[0][1]!.headers as Headers).get("Authorization")).toBe("Bearer abc");
  });

  it("refreshes once on 401 and retries", async () => {
    setToken("old");
    const f = vi.spyOn(globalThis, "fetch")
      .mockImplementationOnce(() => res(401, { detail: "expired" }))
      .mockImplementationOnce(() => res(200, { access_token: "new" }))
      .mockImplementationOnce(() => res(200, { data: 1 }));
    expect(await api("/x")).toEqual({ data: 1 });
    expect(f).toHaveBeenCalledTimes(3);
  });

  it("surfaces API error messages", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => res(409, { detail: "Username already taken" }));
    await expect(api("/auth/register")).rejects.toMatchObject({ status: 409, message: "Username already taken" });
    await expect(api("/auth/register")).rejects.toBeInstanceOf(ApiError);
  });
});

describe("ui", () => {
  it("formats money", () => expect(money(1234.5)).toBe("$1,234.50"));

  it("renders tables and KPIs", () => {
    render(<><Kpi label="Active" value={3} /><Table rows={[{ a: "Netflix", b: 15.49 }]} cols={[["a", "Name"], ["b", "Price", money]]} /></>);
    expect(screen.getByText("Netflix")).toBeInTheDocument();
    expect(screen.getByText("$15.49")).toBeInTheDocument();
    expect(screen.getByText("Active")).toBeInTheDocument();
  });
});
