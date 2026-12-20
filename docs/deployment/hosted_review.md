# Hosted application review

Reviewed 5-6 November 2026 after the user's Modal deployments. The initial
checks below preceded streaming; the streaming deployment is verified in the
follow-up section. URL: https://moizishere-droid--medrag.modal.run/

## Observed results

- Initial loading page eventually transitioned to the working interface after
  model/database initialization. A deployment success message alone does not
  mean the application has finished startup.
- All seven public HTTP checks passed: dependencies, required authentication,
  anonymous session denial, API documentation proxy path, OpenAPI schema,
  frontend and frontend health.
- Created the requested test account. The application uses usernames and has
  no email field. Passwords and tokens are omitted from this report.
- Sign-in, sign-out, wrong-password feedback and sign-in again worked. Refresh
  restored the signed-in account and selected chat; refresh after sign-out
  stayed signed out.
- An English metformin question produced a cited answer, and a contextual
  contraindications follow-up retained the drug context.
- An Urdu hypertension request produced an Urdu table with per-row citations,
  preserved values/units, and a distinction between treatment targets and
  diagnostic criteria. Original WHO source excerpts remained in English and
  were labeled as original text.
- Source links and a verified dengue classification figure rendered. When the
  request named Figure 1 but only the relevant Figure 2 was retrieved, the
  answer identified that limitation and attached the available Figure 2.
- A synthetic PDF was uploaded and indexed. The correct unique test code was
  returned with an uploaded-document citation.
- A new chat did not list the uploaded PDF and said it could not access its test
  code. The original chat retained its history and PDF inventory after signing
  out and back in. This was a cross-chat check; a second-account ownership test
  was not repeated on the hosted deployment.
- Topics/source navigation displayed the 36 configured topics and provider links.

Selected hosted chat logs recorded total backend durations of 9.503, 9.952 and
8.082 seconds for the follow-up, Urdu and PDF requests. These exclude browser
rendering overhead and are not a four-second performance result. The local
streaming update is intended to expose generated text earlier, rather than
claim that those total durations disappear.

The read-only HTTP checker initially tried to parse the startup HTML as JSON.
It now reports an unready API cleanly for non-JSON/non-object responses; both
regression tests pass. This is a local verification-script fix and does not
require redeploying the application by itself.

These are representative functional checks, not proof of clinical correctness,
exhaustive security testing or continuous availability. Test conversations and
the synthetic upload remain in the requested account for inspection. Local
screenshots and the synthetic fixture are kept in ignored ci-reports/hosted.
The streaming feature was subsequently redeployed and verified as recorded below.


## Streaming deployment verified - 6 November 2026

The user redeployed the frontend and backend together. After startup readiness,
all seven public route/authentication checks passed again. Using the authorized
test account, a real research question returned text/event-stream with 181
nonempty text deltas. First text arrived at 7.992 seconds; the completion event
arrived at 9.523 seconds with two citations. A subsequent history read matched
the completed answer exactly and included the saved citations.

A second, longer question was submitted through the browser. The interface showed
Writing your answer and a draft with the streaming cursor while the request was
still running. Once complete, the progress/cursor disappeared and the final
source panel appeared. Reloading the browser restored both answers and source
references. The test chat remains available in the test account.

This confirms progressive delivery on the hosted app, not a four-second first-
text or total-latency guarantee. The measured request still waited almost eight
seconds for first text because preparation/retrieval precede generation. It is
one timing sample, not a latency percentile or load test. No GitHub push was
performed; Git commands remain pending the user's approval.
