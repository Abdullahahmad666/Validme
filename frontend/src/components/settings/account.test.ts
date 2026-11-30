import { afterEach, describe, expect, it, vi } from "vitest";
import { needsReauth, pendingEmail } from "@/components/settings/AccountEmail";
import { DELETION_EFFECTS } from "@/components/settings/DeleteAccount";
import { api } from "@/services/api";
import { auth, AuthError } from "@/services/auth";

const respond = (status: number, body: unknown) => vi.fn().mockResolvedValue({ status, json: async () => body });

afterEach(() => vi.unstubAllGlobals());

describe("sign-in email change", () => {
  it("finds the pending address: unverified and not the sign-in one", () => {
    expect(pendingEmail(undefined)).toBeNull();
    expect(pendingEmail([{ email: "a@x.test", primary: true, verified: true }])).toBeNull();
    expect(
      pendingEmail([
        { email: "a@x.test", primary: true, verified: true },
        { email: "b@x.test", primary: false, verified: false },
      ]),
    ).toBe("b@x.test");
  });

  it("posts the new address to allauth and returns the address list", async () => {
    vi.stubGlobal("document", { cookie: "csrftoken=tok" });
    const list = [
      { email: "a@x.test", primary: true, verified: true },
      { email: "b@x.test", primary: false, verified: false },
    ];
    const fetch = respond(200, { status: 200, data: list });
    vi.stubGlobal("fetch", fetch);
    expect(await auth.changeEmail("b@x.test")).toEqual(list);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe("/_allauth/browser/v1/account/email");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ email: "b@x.test" });
    expect((init.headers as Headers).get("X-CSRFToken")).toBe("tok");
  });

  it("surfaces allauth's field error (e.g. an address another account uses)", async () => {
    vi.stubGlobal("document", { cookie: "" });
    vi.stubGlobal(
      "fetch",
      respond(400, { status: 400, errors: [{ code: "invalid", param: "email", message: "Another account already uses this email." }] }),
    );
    const err = await auth.changeEmail("taken@x.test").catch((e) => e);
    expect(err).toBeInstanceOf(AuthError);
    expect((err as AuthError).fieldErrors().email).toBe("Another account already uses this email.");
  });
});

describe("re-authentication", () => {
  it("recognises allauth's 'confirm it's you first' answer, and nothing else", () => {
    expect(needsReauth(new AuthError(401, []))).toBe(true);
    expect(needsReauth(new AuthError(400, []))).toBe(false);
    expect(needsReauth(new Error("x"))).toBe(false);
  });

  it("posts the password to allauth's reauthenticate endpoint", async () => {
    vi.stubGlobal("document", { cookie: "csrftoken=tok" });
    const fetch = respond(200, { status: 200, data: {} });
    vi.stubGlobal("fetch", fetch);
    await auth.reauthenticate("pw");
    expect(fetch.mock.calls[0][0]).toBe("/_allauth/browser/v1/auth/reauthenticate");
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ password: "pw" });
    vi.stubGlobal("fetch", respond(400, { status: 400, errors: [{ code: "incorrect_password", param: "password", message: "Incorrect password." }] }));
    await expect(auth.reauthenticate("bad")).rejects.toBeInstanceOf(AuthError);
  });
});

describe("delete account", () => {
  it("sends the password (or the typed email) to /me/delete", async () => {
    vi.stubGlobal("document", { cookie: "csrftoken=tok" });
    const fetch = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetch);
    await api.deleteAccount({ password: "pw" });
    await api.deleteAccount({ confirm_email: "a@x.test" });
    expect(fetch.mock.calls.map(([u, i]) => [u, i.method, JSON.parse(i.body)])).toEqual([
      ["/api/me/delete", "POST", { password: "pw" }],
      ["/api/me/delete", "POST", { confirm_email: "a@x.test" }],
    ]);
  });

  it("says plainly what goes, including a paid plan", () => {
    const all = DELETION_EFFECTS.join(" ");
    for (const part of ["Every project", "research credits", "API keys", "plan is cancelled now, with no refund"]) expect(all).toContain(part);
  });
});
