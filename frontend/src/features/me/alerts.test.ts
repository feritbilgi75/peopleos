import { describe, expect, it } from "vitest";
import { alertView } from "./alerts";
import { changedFields } from "./PersonalForm";
import { days, hoursLabel, stagger } from "./shared";
import { me } from "./testData";
import type { EssAlert } from "@/services/hr/ess";

const alert = (kind: string, over: Partial<EssAlert> = {}): EssAlert => ({ kind, severity: "warning", subject: "Thing", due_date: "2026-12-14", days_left: 20, path: "/me", ...over });

describe("alertView", () => {
  it("gives every server alert kind a pill with text, a sentence and a link label", () => {
    const kinds = ["qualification_expired", "qualification_expiring", "contract_ending", "probation_ending", "timesheet_rejected", "bank_change_pending", "bank_change_rejected"];
    for (const kind of kinds) {
      const v = alertView(alert(kind));
      expect(v.pill.length, kind).toBeGreaterThan(2);
      expect(v.text.length, kind).toBeGreaterThan(10);
      expect(v.linkLabel, kind).toMatch(/^Open/);
    }
  });

  it("names the date and the days left", () => {
    expect(alertView(alert("qualification_expiring", { subject: "Forklift licence", days_left: 20 })).text).toBe("Forklift licence expires on 14 Dec 2026 (in 20 days).");
    expect(alertView(alert("qualification_expiring", { days_left: 1 })).text).toContain("(tomorrow)");
    expect(alertView(alert("qualification_expiring", { days_left: 0 })).text).toContain("(today)");
    expect(alertView(alert("qualification_expired", { subject: "Fire marshal", due_date: "2026-11-19", days_left: -5 })).text).toBe("Fire marshal expired on 19 Nov 2026.");
  });

  it("falls back to the subject for an unknown kind", () => {
    expect(alertView(alert("something_new", { subject: "Read this" })).text).toBe("Read this");
  });
});

describe("changedFields", () => {
  const profile = me().profile;
  const same = { phone: profile.phone, home_city: profile.home_city, emergency_contact_name: "", emergency_contact_phone: "" };

  it("is empty when nothing changed", () => {
    expect(changedFields(same, profile)).toEqual({});
  });

  it("returns the changed fields only", () => {
    expect(changedFields({ ...same, phone: "+90 532 111 2233" }, profile)).toEqual({ phone: "+90 532 111 2233" });
  });

  it("turns an emptied emergency contact into null", () => {
    const withContact = { ...profile, emergency_contact_name: "Jordan", emergency_contact_phone: "+90 532 999 8877" };
    expect(changedFields(same, withContact)).toEqual({ emergency_contact_name: null, emergency_contact_phone: null });
  });
});

describe("formatting", () => {
  it("writes hours and days plainly", () => {
    expect(hoursLabel(2310)).toBe("38 h 30 min");
    expect(hoursLabel(120)).toBe("2 h");
    expect(hoursLabel(45)).toBe("45 min");
    expect(days("10.0")).toBe("10");
    expect(days("2.5")).toBe("2.5");
    expect(days(null)).toBe("—");
  });

  it("derives the entrance order from the model's time token, with no fixed duration", () => {
    expect(stagger(0).animationDelay).toBe("calc(var(--enter-time) * 0)");
    expect(String(stagger(3).animationDelay)).toContain("var(--enter-time)");
    expect(stagger(99).animationDelay).toBe(stagger(8).animationDelay); // the tail does not wait forever
  });
});
