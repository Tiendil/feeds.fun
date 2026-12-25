import {describe, expect, it} from "vitest";

import {EntitlementKind, SubscriptionStatus} from "@/logic/enums";
import {subscriptionCards} from "@/logic/subscriptions";
import type {ProductStateSubscription} from "@/logic/types";

describe("subscriptionCards", () => {
  const periodStartsAt = new Date(2026, 10, 7, 12);
  const periodEndsAt = new Date(2026, 11, 7, 12);
  const expectedRenewalAt = new Date(2026, 11, 8);
  const endsAt = new Date(2027, 0, 7);
  const subscription: ProductStateSubscription = {
    benefitTitle: "Monthly developer",
    benefitDescription: "Daily and monthly tokens",
    activeBenefits: [],
    status: SubscriptionStatus.Active,
    startedAt: new Date(2026, 9, 7),
    periodStartsAt,
    periodEndsAt,
    expectedRenewalAt: null,
    endsAt: null
  };

  it("returns no cards for an empty list", () => {
    expect(subscriptionCards([], periodStartsAt)).toEqual([]);
  });

  it("hides ended subscriptions and preserves the order of those still visible", () => {
    const scheduled = {...subscription, endsAt};
    const cards = subscriptionCards(
      [
        scheduled,
        {...subscription, status: SubscriptionStatus.Ended},
        {...subscription, endsAt: periodEndsAt},
        {...subscription, endsAt: periodStartsAt, status: SubscriptionStatus.Paused},
        subscription
      ],
      periodEndsAt
    );

    expect(cards.map((card) => card.subscription)).toEqual([scheduled, subscription]);
  });

  it.each([
    {now: periodEndsAt, dates: {endsAt}},
    {now: expectedRenewalAt, dates: {}},
    {now: expectedRenewalAt, dates: {expectedRenewalAt}}
  ])("shows an expired active period at $now with $dates", ({now, dates}) => {
    const [card] = subscriptionCards([{...subscription, ...dates}], now);

    expect(card.badge).toEqual({text: "Period expired", class: expect.stringContaining("bg-yellow-")});
    expect(card.dateText).toBe("Period ended Dec 7, 2026");
  });

  it.each([{endsAt}, {expectedRenewalAt}])("shows the upcoming period before its start with %o", (dates) => {
    const [card] = subscriptionCards([{...subscription, ...dates}], new Date(periodStartsAt.getTime() - 1));

    expect(card.badge).toEqual({text: "Upcoming", class: expect.stringContaining("bg-blue-")});
    expect(card.dateText).toBe("Period starts Nov 7, 2026");
  });

  it.each([
    {dates: {endsAt, expectedRenewalAt}, dateText: "Ends Jan 7, 2027"},
    {dates: {expectedRenewalAt}, dateText: "Renews Dec 8, 2026"},
    {dates: {}, dateText: "Current period ends Dec 7, 2026"}
  ])("shows '$dateText' from the start of an active period", ({dates, dateText}) => {
    const activeBenefits = [{kind: EntitlementKind.DayTokens, value: 2000}];
    const [card] = subscriptionCards([{...subscription, ...dates, activeBenefits}], periodStartsAt);

    expect(card.badge).toEqual({text: "Active", class: expect.stringContaining("bg-green-")});
    expect(card.dateText).toBe(dateText);
    expect(card.subscription.activeBenefits).toEqual(activeBenefits);
  });

  it("keeps a period active until the last millisecond even with no current benefits", () => {
    const [card] = subscriptionCards([subscription], new Date(periodEndsAt.getTime() - 1));

    expect(card.badge.text).toBe("Active");
  });

  it.each([
    {status: SubscriptionStatus.Pending, text: "Pending", color: "blue"},
    {status: SubscriptionStatus.Trialing, text: "Trialing", color: "blue"},
    {status: SubscriptionStatus.PastDue, text: "Past due", color: "yellow"},
    {status: SubscriptionStatus.Paused, text: "Paused", color: "yellow"}
  ])("keeps the $status badge outside the period", ({status, text, color}) => {
    const [card] = subscriptionCards([{...subscription, status, endsAt}], periodEndsAt);

    expect(card.badge).toEqual({text, class: expect.stringContaining(`bg-${color}-`)});
    expect(card.dateText).toBe("Ends Jan 7, 2027");
  });
});
