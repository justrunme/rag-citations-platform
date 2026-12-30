---
id: slo-multi-window-burn-rate
title: SLO multi-window burn rate alerts
source_url: https://docs.platform.example/sre/slo-multi-window-burn-rate
updated_at: "2026-01-15"
owner: platform-sre
access: public
acl: ["public"]
---

# SLO multi-window burn rate alerts

An SLO states the reliability target for a service over a compliance window. Error budget is the allowed unreliability. Burn rate alerts detect budget consumption fast enough to page a human before the monthly budget is gone.

## SLIs and a 99.9 percent error budget

A request availability SLI is the ratio of good events to valid events. Good events are successful responses under the latency bound. Valid events exclude client errors that the service contract treats as caller faults, if that exclusion is documented.

A 99.9 percent SLO over 30 days allows a 0.1 percent error budget. In a 30 day window that is about 43.2 minutes of full unavailability, or an equivalent mix of partial errors. Burn rate 1.0 means the service consumes budget at the exact pace that exhausts 100 percent of the budget in the SLO window. Burn rate 14.4 means the service consumes budget 14.4 times faster than that steady pace.

## Multi-window pairing

A single long window is slow to fire and slow to reset. A single short window is noisy. Multi-window alerts require both a long window and a short window to exceed the same burn rate. The short window confirms the incident is still happening. The long window confirms the budget impact is real.

## Page versus ticket thresholds

Use two page alerts and two ticket alerts for a typical 30 day SLO.

Page, high burn:

- 14.4x burn over 1 hour, confirmed by 14.4x burn over 5 minutes.
- This pace consumes about 2 percent of a 30 day budget in one hour.

Page, medium burn:

- 6x burn over 6 hours, confirmed by 6x burn over 30 minutes.
- This pace consumes about 5 percent of a 30 day budget in six hours.

Ticket, slower burn:

- 3x burn over 1 day, confirmed by 3x burn over 2 hours.
- 1x burn over 3 days, confirmed by 1x burn over 6 hours.

14.4x and 6x are page thresholds because they threaten the budget inside a shift. 3x and 1x are ticket thresholds because they can wait for business hours if the service is still serving most traffic.

## Implementation notes

Record good and valid event counters. Compute burn rate as the observed error ratio divided by the allowed error ratio `(1 - SLO)`. Evaluate both windows in the same alert expression. Route page alerts to the on-call rotation and ticket alerts to the owning team queue. After an incident, compare budget consumed with the alert that fired. If pages fire on brief blips, the short window is too sensitive. If pages fire after the budget is already gone, the long window is too slow.
