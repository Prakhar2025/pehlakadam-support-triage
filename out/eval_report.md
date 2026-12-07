# Evaluation & Cost Report

- **Generated (UTC):** 2026-12-07 15:00:45 UTC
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

Pricing: classifier `$0.035/1M` in, `$0.14/1M` out; drafter `$0.06/1M` in, `$0.24/1M` out; `FX = Rs 92.73/USD`.

| Mode | Calls (per 200) | Input Tokens | Output Tokens | USD / 1,000 msgs | INR / 1,000 msgs |
|---|---|---|---|---|---|
| Batched 25/call (no cache) | 10 | 13859 | 3170 | `$0.004644` | `Rs 0.4307` |
| Batched 25/call (with dedup cache) | 9 | 12293 | 2742 | `$0.004071` | `Rs 0.3775` |
| Naive 1-by-1 baseline (projected from prompt size) | 200 | - | - | `$0.035463` | `Rs 3.2885` |
| Full classify + auto-draft all 1,000 replies | - | - | - | `$0.069144` | `Rs 6.4117` |

## 10 Drafted Replies & Guardrail Verification

| ID | Intent | Lang | Words | Guard | Customer Message | Draft Reply |
|---|---|---|---|---|---|---|
| `M010` | `payment_failed` | `hinglish` | 18 | PASS (att 1) | sir paisa kat gaya but course nahi khula asap | Apologies for the inconvenience. Debited paisa auto-reverses in 5-7 working days. Kindly share your exact UPI transaction ID. |
| `M018` | `payment_failed` | `english` | 24 | PASS (att 1) | payment failed but money debited from my account | We're sorry for the payment failure. The debited amount will auto-reverse within 5-7 working days. Please provide your UPI transaction ID for further assistance. |
| `M012` | `refund_request` | `hinglish` | 28 | PASS (att 1) | Bhai refund process kya hai? 3 din pehle liya tha ? | Purchase ke 7 din ke andar refund milta hai agar 30% se kam course dekha hai. Aur bhi koi course switch karna chahte ho toh bata sakte ho. |
| `M005` | `certificate_not_received` | `hinglish` | 19 | PASS (att 2) | Urgent!! Test pass kiya, certificate kab milega? thanks | Aapka certificate 24 ghante ke andar aa jayega. Name correction ke liye 48 ghante lagenge. Thanks for your patience! |
| `M006` | `login_issue` | `hinglish` | 25 | PASS (att 1) | hello sir, otp nahi aa raha login ke liye asap | Hello sir, OTP aane mein kuch der lag sakta hai. 1-2 minutes wait karke try karein. Network ya DND check karein, aur app restart karein. |
| `M061` | `course_access` | `english` | 22 | PASS (att 1) | Hello sir, module 3 locked even after payment? thanks | Hello, we're sorry for the trouble. Please try logging out and back in. If the issue persists, contact support for further assistance. |
| `M021` | `price_question` | `hinglish` | 22 | PASS (att 1) | sir Data Analytics course itna mehenga kyun hai? asap | Sir, standard courses Rs 249 aur Data Analytics Pro Rs 1,499 hai. No discount codes right now, EMI bhi available nahi hai. |
| `M025` | `price_question` | `english` | 23 | PASS (att 1) | Hi, is there any discount code pls | Hi, standard courses are Rs 249 per course and Data Analytics Pro is Rs 1,499. No discount codes right now; EMI not available. |
| `M022` | `job_guarantee_question` | `english` | 14 | PASS (att 1) | after certificate will companies call me ? | We can't promise a job, but our course offers skills, a certificate, and practice. |
| `M004` | `stop_messages` | `hinglish` | 8 | PASS (att 1) | Please help. mat bhejo message baar baar | Aapko messages se unsubscribe kar diya gaya hai. |
