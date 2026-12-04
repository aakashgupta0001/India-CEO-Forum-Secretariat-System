# WhatsApp: feasibility and cost advice (brief section 10)

Draft, 4 December 2026. For discussion. Nothing is connected to WhatsApp.

## Recommendation

Do not integrate WhatsApp now. Keep email as the system's channel. Revisit if members ignore email reminders after a few
months of use. Group chats should stay manual: forward anything that matters to the mail intake or upload it.

## Feasibility

Automated messages need the **WhatsApp Business Platform** (API), not the phone app. From
[Meta's messaging policy](https://whatsappbusiness.com/policy/) (page dated 23 September 2026):

- The recipient must have given their number and opted in. The system's contact consent would need a separate WhatsApp
  opt-in.
- A conversation can only be started with a message template approved by WhatsApp, which it can pause or reject.
- Free-form replies are allowed only within 24 hours of the person's last message.

What would be needed: CII Legal and IT approval, a verified business account, a dedicated number, usually a paid
service provider, a server reachable from the internet to receive replies (this system runs on one office computer),
and an updated privacy notice, since member data would pass through Meta.

Reading or archiving existing group chats: we found no official statement that the platform allows it. Do not plan on
it without written confirmation.

## Cost (unverified)

Meta charges per delivered message. **Meta's own pricing page could not be opened**, so these figures come from
third-party summaries and must be checked at <https://developers.facebook.com/docs/whatsapp/pricing>:

| Item | Reported for India |
|---|---|
| Utility message (for example, a reminder) | about ₹0.115 |
| Marketing message (for example, a newsletter or invitation) | about ₹0.86 |
| Replies within the 24-hour window | sources disagree: free, or free up to a monthly limit from October 2026 |
| Added on top | GST, and the service provider's fee (varies widely) |

Sources: [productgrowth.in](https://productgrowth.in/tools/engagement/whatsapp-business-platform/),
[amomic.in](https://amomic.in/blog/whatsapp-business-api-pricing-india).

Illustration only: 200 people receiving 8 reminders and 2 invitations a month is 1,600 utility and 400 marketing
messages, about ₹530 a month before GST and provider fees. Which category a message falls in is Meta's decision. The
larger costs are likely to be the provider's fee, hosting and the work to build and maintain it, none of which is
quoted here.
