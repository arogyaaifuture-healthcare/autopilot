# Prices and how they were worked out

Provider rates were read on 28 December 2026. Costs per action are **estimates** from those rates and the request sizes in the code.
They are not measured bills: compare them with your real invoices after the first week.

## What buyers pay
| Pack | Credits | India (UPI) | Outside India (PayPal) | 1-minute Shorts | 10-minute videos |
|---|---|---|---|---|---|
| Trial | 35 | ₹199 | $2.99 | 17 | 1 |
| Starter | 100 | ₹499 | $6.99 | 50 | 5 |
| Creator | 500 | ₹1,999 | $24.99 | 250 | 25 |
| Studio | 2,000 | ₹6,999 | $84.99 | 1,000 | 100 |

Video counts assume the Google voice and free stock footage: 1 credit a minute for the script and 1 for the voice.
Sarvam voice makes it 3 credits a minute in total, ElevenLabs 4. SEO text, topic ideas, email and comment replies are extra.
New accounts get 20 free credits, once per email address.

## What a credit can cost you
| Action | Charged | Estimated cost to you |
|---|---|---|
| Script, per minute | 1 | ₹1.5-2 (about ₹4 for a single 1-minute script) |
| Google voice, per minute | 1 | ₹0 within the free 4 million characters a month, then about ₹0.35 |
| Sarvam voice (bulbul:v3), per minute | 2 | about ₹3.2 with GST |
| ElevenLabs v3, per minute | 3 | about ₹6.7 |
| Topic ideas | 2 | about ₹3-4 |
| SEO text / new-upload text / channel report / email reply / 20 comments | 1 | about ₹1-3 |
| Shorts finder | 2 | about ₹4 for a long transcript |
| AI image (GPT Image 2.5, low) | 2 | about ₹0.45 |
| AI clip (Runway gen4_turbo, 5 s) | 10 + 2 | about ₹24 |

Planning figure: **₹2.5 a credit in the worst case, about ₹1.2 in normal use** (Google voice).

## What is left from a sale
Assumes 18% GST is included in the rupee price (ask your accountant; if you are not GST registered you keep more).

| Pack | India, after GST and Razorpay (2% + GST) | Outside, after PayPal (about 5.2% + 3% currency + $0.35) | Cost, normal / worst |
|---|---|---|---|
| Trial | ₹164 | ₹222 | ₹42 / ₹88 |
| Starter | ₹411 | ₹563 | ₹120 / ₹250 |
| Creator | ₹1,647 | ₹2,100 | ₹600 / ₹1,250 |
| Studio | ₹5,766 | ₹7,200 | ₹2,400 / ₹5,000 |

Fixed costs are not in the table: the server (allow about ₹4,000-6,000 a month, not quoted from a provider), the domain, and the 20
free credits of each new account (up to ₹50 each). At about ₹290 left per Starter pack, roughly 20 packs a month cover the server.

## Rates used
- Claude Sonnet 5.6: $2 input, $10 output per million tokens; thinking is billed as output.
  https://platform.claude.com/en/docs/about-claude/pricing
- Google Text-to-Speech WaveNet: 4 million characters free a month, then $4 per million. https://cloud.google.com/text-to-speech/pricing
- Sarvam bulbul:v3: ₹3 per 1,000 characters plus GST. https://docs.sarvam.ai/api/getting-started/pricing
- ElevenLabs v3: $0.08 per 1,000 characters. https://elevenlabs.io/pricing/api
- GPT Image 2.5 low: about $0.0047 an image (third-party summary). https://www.tubetube.io/gpt-image-pricing
- Runway gen4_turbo: $0.05 a second. https://dev.runway.com/pricing
- Razorpay UPI: 2% platform fee plus GST. https://razorpay.com/blog/payment-gateway-quote-to-bill-checklist/
- PayPal India, receiving: 4.4% + $0.30, 3% currency spread. https://pep.paypal.com/in/webapps/mpp/merchant-fees
- Exchange rate: ₹92.85 per dollar (23 December 2026).
  https://www.poundsterlinglive.com/data/currencies/usd-pairs/USDINR-exchange-rate/history/2026
