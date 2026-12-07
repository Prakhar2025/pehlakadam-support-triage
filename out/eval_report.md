# Evaluation & Cost Report

- **Generated (UTC):** 2026-12-07 13:45:11 UTC
- **Classifier Model:** `bedrock` / `us.amazon.nova-micro-v1:0`
- **Drafter Model:** `bedrock` / `us.amazon.nova-lite-v1:0`
- **Batch size:** 25 | **Dedup cache:** True
- **Dataset size:** 200 messages (173 unique sent, 27 cache hits)
- **Repair calls:** 3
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

Pricing: classifier `$0.035/1M` in, `$0.14/1M` out; drafter `$0.06/1M` in, `$0.24/1M` out; `FX = Rs 85.0/USD`.

| Mode | Calls (per 200) | Input Tokens | Output Tokens | USD / 1,000 msgs | INR / 1,000 msgs |
|---|---|---|---|---|---|
| Batched 25/call (no cache) | 10 | 13859 | 3170 | `$0.004644` | `Rs 0.3948` |
| Batched 25/call (with dedup cache) | 10 | 13162 | 2747 | `$0.004226` | `Rs 0.3592` |
| Naive 1-by-1 baseline (projected from prompt size) | 200 | - | - | `$0.035455` | `Rs 3.0137` |
| Full classify + auto-draft all 1,000 replies | - | - | - | `$0.057013` | `Rs 4.8461` |

## 10 Drafted Replies & Guardrail Verification

| ID | Intent | Lang | Words | Guard | Customer Message | Draft Reply |
|---|---|---|---|---|---|---|
| `M010` | `payment_failed` | `hinglish` | 18 | PASS (att 1) | sir paisa kat gaya but course nahi khula asap | Apologies for the issue. Debited paisa auto-reverses in 5-7 working days. Please share your UPI transaction ID. Thanks. |
| `M018` | `payment_failed` | `english` | 21 | PASS (att 1) | payment failed but money debited from my account | Your payment failed, but the money will auto-reverse within 5-7 working days. Please share your UPI transaction ID for further assistance. |
| `M012` | `refund_request` | `hinglish` | 24 | PASS (att 1) | Bhai refund process kya hai? 3 din pehle liya tha ? | Agar course ka 30% se kam dekha hai, toh 7 din pehle refund milega. Aur agar zyada dekha hai, toh course switch offer hai. |
| `M005` | `certificate_not_received` | `hinglish` | 16 | PASS (att 1) | Urgent!! Test pass kiya, certificate kab milega? thanks | Aapka certificate 24 ghante mein aa jayega. Naam correction ke liye 48 ghante lagte hain. Thanks! |
| `M006` | `login_issue` | `hinglish` | 23 | PASS (att 1) | hello sir, otp nahi aa raha login ke liye asap | Hello, aap 1-2 minutes wait karke phir se try karein. Network ya DND check karein. Registered number/email verify karein aur app restart karein. |
| `M061` | `course_access` | `english` | 26 | PASS (att 1) | Hello sir, module 3 locked even after payment? thanks | Hello, we're sorry for the trouble. Please wait 24 hours for modules to unlock. If still locked, check your email for a confirmation or contact support. |
| `M021` | `price_question` | `hinglish` | 23 | PASS (att 1) | sir Data Analytics course itna mehenga kyun hai? asap | Sir, Data Analytics course Rs 249 per course aur Data Analytics Pro Rs 1,499 hai. No discount codes right now, EMI not available. |
| `M025` | `price_question` | `english` | 27 | PASS (att 1) | Hi, is there any discount code pls | Hi, our courses are priced at Rs 249 each, and Data Analytics Pro is Rs 1,499. Currently, we don't have any discount codes. EMI is not available. |
| `M022` | `job_guarantee_question` | `english` | 16 | PASS (att 1) | after certificate will companies call me ? | Our course provides skills, a certificate, and practice. We can't promise a job, placement, or internship. |
| `M004` | `stop_messages` | `hinglish` | 8 | PASS (att 1) | Please help. mat bhejo message baar baar | Aapko messages se unsubscribe kar diya gaya hai. |
