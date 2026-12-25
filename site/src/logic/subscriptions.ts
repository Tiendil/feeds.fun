import {SubscriptionStatus} from "@/logic/enums";
import type {ProductStateSubscription} from "@/logic/types";

type SubscriptionBadge = {
  readonly text: string;
  readonly class: string;
};

type SubscriptionCard = {
  readonly subscription: ProductStateSubscription;
  readonly badge: SubscriptionBadge;
  readonly dateText: string;
};

const statusBadges: Record<Exclude<SubscriptionStatus, SubscriptionStatus.Ended>, SubscriptionBadge> = {
  [SubscriptionStatus.Pending]: {text: "Pending", class: "bg-blue-100 text-blue-900"},
  [SubscriptionStatus.Trialing]: {text: "Trialing", class: "bg-blue-100 text-blue-900"},
  [SubscriptionStatus.Active]: {text: "Active", class: "bg-green-100 text-green-900"},
  [SubscriptionStatus.PastDue]: {text: "Past due", class: "bg-yellow-100 text-yellow-900"},
  [SubscriptionStatus.Paused]: {text: "Paused", class: "bg-yellow-100 text-yellow-900"}
};

const dateFormatter = new Intl.DateTimeFormat("en-US", {dateStyle: "medium"});

export function subscriptionCards(subscriptions: readonly ProductStateSubscription[], now: Date): SubscriptionCard[] {
  const cards: SubscriptionCard[] = [];

  for (const subscription of subscriptions) {
    const {status, endsAt, expectedRenewalAt, periodStartsAt, periodEndsAt} = subscription;

    if (status === SubscriptionStatus.Ended || (endsAt !== null && endsAt <= now)) {
      continue;
    }

    let badge = statusBadges[status];
    let dateText: string;

    if (status === SubscriptionStatus.Active && periodEndsAt <= now) {
      badge = {text: "Period expired", class: "bg-yellow-100 text-yellow-900"};
      dateText = `Period ended ${dateFormatter.format(periodEndsAt)}`;
    } else if (status === SubscriptionStatus.Active && periodStartsAt > now) {
      badge = {text: "Upcoming", class: "bg-blue-100 text-blue-900"};
      dateText = `Period starts ${dateFormatter.format(periodStartsAt)}`;
    } else if (endsAt !== null) {
      dateText = `Ends ${dateFormatter.format(endsAt)}`;
    } else if (expectedRenewalAt !== null) {
      dateText = `Renews ${dateFormatter.format(expectedRenewalAt)}`;
    } else {
      dateText = `Current period ends ${dateFormatter.format(periodEndsAt)}`;
    }

    cards.push({subscription, badge, dateText});
  }

  return cards;
}
