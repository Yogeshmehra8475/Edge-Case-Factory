# Edge Case Factory

## Quick start (Hindi / Hinglish)

Edge Case Factory ek chhota local app hai. Aap feature ke rules likhte hain,
app test-case **suggestions** dikhata hai, aur phir un suggestions ko apne
built-in coupon example ke against measure karta hai. Yeh aapke project ya
uploaded code ko test nahi karta.

### App chalaayein

1. Python 3.9 ya newer install ho. Project folder mein PowerShell/terminal
   kholkar chalayein:

   ```powershell
   py -3 app.py
   ```

   Agar `py` command available nahi hai, `python app.py` try karein.
2. Browser mein <http://127.0.0.1:8000> kholein. Page khulte hi offline demo
   ke 8 fixed coupon examples aa jaate hain—API key, Gemini ya internet ki
   zaroorat nahi.
3. App band karne ke liye usi terminal mein **Ctrl+C** dabayein.

**Port 8000 busy hai?** App ko doosre port par chalaayein:

```powershell
py -3 app.py --port 8001
```

Phir <http://127.0.0.1:8001> kholein. Band karne ke liye usi terminal mein
**Ctrl+C** dabayein.

### Use kaise karein

1. **Feature specification** box mein rules likhein ya pehle se diya example
   edit karein. Example: “SAVE10 par $50 ya zyada ke order ko 10% off do,
   discount $20 par cap karo, coupon ko case-insensitive rakho, aur unknown
   coupon reject karo.”
2. **Generate offline demo** dabane par 8 fixed example scenarios milte hain.
   Yeh offline rehta hai aur aapki specification se naye cases nahi banata.
3. Har case mein subtotal ya coupon edit kar sakte hain. **Evaluate suite**
   dabane par:
   - **Expected** = documented coupon rules ka reference result.
   - **Actual** = app ke built-in coupon model ka result.
   - **Requirement coverage** = paanch fixed coupon checks mein se kitne aapke
     current cases ne cover kiye.
   - **Mutation score** = paanch built-in toy bugs mein se kitne cases ne
     pakde.
4. **Export tests** ek Python test-file suggestion download karta hai. Use
   review karein; app exported file ko khud nahi chalata.

Coverage ya mutation score sirf is coupon demo ke inputs aur toy model ke baare
mein batate hain—yeh aapke apne software ki quality ka score nahi hai. Offline
aur Gemini-generated cases dono suggestions hain, verified tests nahi.

### Gemini (optional)

**Generate with Gemini** alag feature hai. Iske liye server par Gemini setup aur
internet chahiye; yeh aapki specification Google ko bhejta hai. Is integration
ko abhi live API request se verify nahi kiya gaya hai, isliye model/account ke
hisab se request fail ho sakti hai. Free-tier eligibility, quota aur limits
model, region aur account ke hisab se badal sakte hain—free access guaranteed
nahi hai. Pehle neeche **Optional Gemini generation** ke setup aur data-use
notes padhein.

## About this project

This no-dependency local MVP turns a feature specification into structured
test-case suggestions. It includes a deterministic discount/coupon model,
editable scenario inputs, measured expected-versus-actual results, five
requirement probes, five explicit toy mutants, and a Python test-file export.

## Run locally

Requires Python 3.9 or newer. No packages, build step, or network access are
needed for the offline demo.

```powershell
py -3 app.py
```

Open <http://127.0.0.1:8000>. Stop the server with Ctrl+C. If the `py` launcher
is unavailable, use `python app.py`. The server binds to loopback by default.
Optional `EDGECASE_HOST` and `EDGECASE_PORT` environment variables change the
bind address and port. If port 8000 is already occupied, choose another port:

```powershell
py -3 app.py --port 8001
```

The explicit `--port` option takes precedence over `EDGECASE_PORT`.

Run the automated tests in another terminal:

```powershell
py -3 -m unittest discover -v
```

## Optional Gemini generation

AI generation is optional and is never used by the offline demo. Set the API
key in the server process environment, then restart the app. Create and manage
your own key through Google's Gemini API / AI Studio; this project does not
create, retrieve, or persist API keys.

```powershell
$env:GEMINI_API_KEY = "your-key"
$env:GEMINI_MODEL = "gemini-helium"
py -3 app.py
```

`GEMINI_API_KEY` is required; `GEMINI_MODEL` defaults to
`gemini-helium` (listed by Google with a free tier; quotas and terms
may vary and change).
Requests go only to Google's fixed OpenAI-compatible endpoint:
`https://generativelanguage.googleapis.com/v1beta/openai/chat/completions`.
There is no configurable provider URL, and HTTP redirects are not followed, so
the app cannot forward the key to a user-selected or redirecting host.

The feature specification is sent to Google for generation. Do not submit
personal, confidential, or otherwise sensitive information unless you have
reviewed Google's current Gemini API terms and data-use settings and are
authorized to send it. Google's handling and retention are governed by the
applicable Google service terms and account configuration; this local app
cannot change them. Gemini free-tier availability, eligible models, quotas,
rate limits, and data-use terms can vary by region and account and may change.
Check Google's current Gemini API pricing, quota, and terms before use; do not
assume a request is free or that a quota is guaranteed.

Requests use a 90-second timeout to allow slower free-tier responses, JSON
response mode, an 8,192-token generation limit, and a 500,000-byte response
limit. Provider output must be JSON containing 5 to 12 cases, with strict
validation of fields, IDs, numeric ranges, and lengths. Malformed, truncated,
oversized, and schema-invalid responses produce actionable errors rather than
silently falling back to demo content. The key is
read only from the server process environment, sent only in the authorization
header to Google's fixed endpoint, and is never returned to the browser,
written to a file, or logged by this app. Avoid putting keys in source files
or shell history; use your environment's appropriate secret handling.

## What's measured

The coupon model has these explicit rules:

- `SAVE10` is case-insensitive and ignores surrounding whitespace.
- It gives 10% off when the subtotal is at least $50.00.
- The discount is capped at $20.00 and rounds half up to cents.
- Unknown or blank codes give no discount; subtotal inputs are non-negative.

The suite's **expected** value is calculated from a separate reference
implementation of those rules. Its **actual** value comes from the built-in
coupon implementation. Coverage and mutation score are computed from the
edited case inputs, not from AI labels or generated explanations. Coverage
checks five fixed probes: an eligible SAVE10 case, both $49.99/$50.00 threshold
values, a case at/above the $20 cap, an unknown non-empty code, and a zero
subtotal. Mutation score counts which of five explicit toy bugs are detected:
exclusive minimum, removed cap, case-sensitive coupon, discount for unknown
codes, and removed minimum check.

## Safety and limitations

- The feature specification can be edited, and AI can suggest structured
  cases for it. However, the offline examples, reference rules, probes, and
  toy mutants are deliberately fixed to the included coupon demo. This is not
  a general-purpose specification interpreter; generated requirement labels
  do not change the measured probes.
- AI output and offline examples are suggestions, not verified tests.
  Evaluation measures only the included toy model and its explicit mutants.
- The live playground is a convenience view of the same coupon rules.
- Uploaded code is not accepted. No generated or uploaded code is executed.
  Exported Python unittest code is downloaded for human review and is never
  run by the app.
- The optional AI provider receives the feature specification. Use only a
  provider you trust and follow its data-handling policies.
- The local server has no authentication and is intended for local use.

## Project layout

- `app.py` — standard-library web server and optional provider integration
- `edgecase_factory.py` — coupon model, reference oracle, validation, and metrics
- `static/` — responsive vanilla HTML, CSS, and JavaScript interface
- `tests/` — standard-library model, API, and export tests
