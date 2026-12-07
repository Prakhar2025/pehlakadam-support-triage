# Evaluation & Cost Report

- **Generated (UTC):** 2026-12-07 14:11:59 UTC
- **Classifier Model:** `bedrock` / `us.amazon.nova-micro-v1:0`
- **Drafter Model:** `bedrock` / `us.amazon.nova-lite-v1:0`
- **Batch size:** 25 | **Dedup cache:** True
- **Dataset size:** 200 messages (173 unique sent, 27 cache hits)
- **Repair calls:** 2
- **Core-text cluster inconsistencies:** 0

## Intent Distribution (200 Messages)

| Intent | Count |
|---|---|
| `certificate_not_received` | 24 |
| `course_access` | 16 |
| `job_guarantee_question` | 23 |
| `login_issue` | 25 |
| `payment_failed` | 19 |
| `price_question` | 34 |
| `refund_request` | 26 |
| `stop_messages` | 33 |

## Cost Per 1,000 Messages (Measured API Usage)

Pricing: classifier `$0.035/1M` in, `$0.14/1M` out; drafter `$0.06/1M` in, `$0.24/1M` out; `FX = Rs 92.73/USD`.

| Mode | Calls (per 200) | Input Tokens | Output Tokens | USD / 1,000 msgs | INR / 1,000 msgs |
|---|---|---|---|---|---|
| Batched 25/call (no cache) | 11 | 14725 | 3175 | `$0.004799` | `Rs 0.4450` |
| Batched 25/call (with dedup cache) | 9 | 12293 | 2742 | `$0.004071` | `Rs 0.3775` |
| Naive 1-by-1 baseline (projected from prompt size) | 200 | - | - | `$0.035463` | `Rs 3.2885` |
| Full classify + auto-draft all 1,000 replies | - | - | - | `$0.057231` | `Rs 5.3070` |

## 10 Drafted Replies & Guardrail Verification

| ID | Intent | Lang | Words | Guard | Customer Message | Draft Reply |
|---|---|---|---|---|---|---|
| `M010` | `payment_failed` | `hinglish` | 18 | PASS (att 1) | sir paisa kat gaya but course nahi khula asap | Apologies for the issue. Debited paisa auto-reverses in 5-7 working days. Please share your UPI transaction ID. Thanks. |
| `M018` | `payment_failed` | `english` | 21 | PASS (att 1) | payment failed but money debited from my account | Your payment failed, but the money will auto-reverse within 5-7 working days. Please share your UPI transaction ID for further assistance. |
| `M012` | `refund_request` | `hinglish` | 25 | PASS (att 1) | Bhai refund process kya hai? 3 din pehle liya tha ? | Agar course ka 30% se kam dekha hai, toh 7 din pehle refund milega. Aur agar zyada dekha hai, toh course switch offer karte hain. |
| `M005` | `certificate_not_received` | `hinglish` | 25 | PASS (att 1) | Urgent!! Test pass kiya, certificate kab milega? thanks | Aapka certificate 24 ghante mein aapke test pass hone ke baad aa jayega. Naam ko sahi karne mein 48 ghante ka time lagta hai. Thanks! |
| `M006` | `login_issue` | `hinglish` | 24 | PASS (att 1) | hello sir, otp nahi aa raha login ke liye asap | Hello, aap 1-2 minutes wait karke phir se try karein. Network, DND ya registered number/email check karein. Agar issue hai toh app restart karein. |
| `M061` | `course_access` | `english` | 26 | PASS (att 1) | Hello sir, module 3 locked even after payment? thanks | Hello, we'll unlock module 3 for you. Please wait a moment. If the issue persists, restart the app or check your network. Thanks for your patience. |
| `M021` | `price_question` | `hinglish` | 23 | PASS (att 1) | sir Data Analytics course itna mehenga kyun hai? asap | Sir, Data Analytics course Rs 249 per course aur Data Analytics Pro Rs 1,499 hai. No discount codes right now, EMI not available. |
| `M025` | `price_question` | `english` | 27 | PASS (att 1) | Hi, is there any discount code pls | Hi, our courses are priced at Rs 249 each. Data Analytics Pro is Rs 1,499. Currently, no discount codes are available, and EMI is not an option. |
| `M022` | `job_guarantee_question` | `english` | 16 | PASS (att 1) | after certificate will companies call me ? | Our course provides skills, a certificate, and practice. We can't guarantee a job, placement, or internship. |
| `M004` | `stop_messages` | `hinglish` | 8 | PASS (att 1) | Please help. mat bhejo message baar baar | Aapko messages se unsubscribe kar diya gaya hai. |
