# Lab 12 — Capstone Engineering Challenge

## 1. Lab overview

**Scenario.** Today Meridian Supply Co.'s go-live review board decides whether KnowledgeHub can be opened to all staff. The board wants four kinds of evidence: the assistant answers questions it has never seen, its own team handles a production fault calmly and correctly, the system can be demonstrated live, and each engineer can explain the code they are responsible for.

**Objective.** Keep your frozen deployment healthy while it is tested with the hidden question set, detect and fix one live incident from your system's own signals, present the system in five minutes, answer two individual questions about your own code, and review another pair's capstone.

**Duration.** 105 minutes in the session, plus up to 24 hours afterwards for the incident postmortem and the peer review.

| Minutes | Block | You |
|---|---|---|
| 0–10 | Briefing | Confirm your slot, station and reviewer; open two SSH terminals |
| 10–25 | Hidden-question run | Code freeze; watch your logs; show the TA three pieces of evidence |
| 25–40 | Live incident | Detect, state the cause, fix, verify |
| 40–85 | Presentations and oral defences | Present at your slot; answer individually; observe the others |
| 85–100 | Peer evaluation and peer review | Two forms, both individual |
| 100–105 | Closing | End-of-course feedback form |

**Pair roles.** During the incident, the driver types on the server and the navigator reads signals, keeps the timeline and talks to the TA. Swap if you get stuck for more than 3 minutes. The presentation is shared: both of you speak. The oral defence is individual: your partner stays silent while you answer.

**What "done" looks like.**

- Your deployment ran `capstone-final` (or `capstone-incident` after a code fix) for the whole session.
- The hidden run completed against your deployment.
- The TA has signed your incident record with a cause sentence and a verification.
- You presented in the fixed order and each of you answered two questions.
- Within 24 hours: a five-line postmortem in each of your engineering logs, and your peer review submitted.

## 2. Required software

| Item | Why |
|---|---|
| Laptop with SSH access to `teamNN.<course-domain>` | You operate your own server during the incident |
| Browser | Admin dashboard, live URL, peer review checks |
| Your password manager | Test-account passwords for the demonstration (typed into a private browser window at the station) |
| uv and your repository at the tag `capstone-final` | Smoke test and acceptance tests |
| Your printed incident first-steps card (task P6) | For the first minutes of the incident |

No AI tools are allowed during the oral defence. During the incident, AI tools may be used only as a tutor or reviewer (Section 6). Close AI tool windows on any machine you use at a station.

## 3. Initial project state

Your capstone is frozen. The tag `capstone-final` was pushed by 23:59 on the evening before the session, and that exact commit is deployed. The README states the deployed commit SHA, and `docs/ACCEPTANCE.md` records your own run of every acceptance test.

Verify in two commands, from your laptop:

```bash
git rev-parse --short capstone-final
curl -s https://teamNN.<course-domain>/api/health/ready
```

PowerShell:

```powershell
git rev-parse --short capstone-final
curl.exe -s https://teamNN.<course-domain>/api/health/ready
```

Expected result: the `version` field in the readiness response equals the short SHA of the tag, and `checks` shows `db` and `gateway` as `ok`. If the versions differ, tell the instructor before minute 10 and roll back to the tagged version.

## 4. Starter code structure

Nothing new is built today. These are the artefacts the challenge relies on (Document 7, Section 2.5). Missing ones lower your capstone score or block an acceptance test.

```text
knowledgehub-ai/  (at tag capstone-final)
├── README.md                     # URL, deployed commit SHA, setup, tests, evals, recovery, test accounts by role (no passwords)
├── SECURITY.md                   # OWASP LLM Top 10 mapping, mitigations, red-team summary, residual risks, NIST AI RMF section
├── AGENTS.md / CLAUDE.md         # agent rules, test commands, forbidden actions
├── docs/
│   ├── ACCEPTANCE.md             # your own run of all 35 acceptance tests, with dates and evidence
│   ├── adr/0001-retrieval-config.md
│   ├── presentation.md           # your 5-minute outline (task P3)
│   └── readiness-review.md       # the signed Session 11 checklist
├── eval/reports/                 # latest retrieval, answer, red-team and multi-turn reports
├── deploy/
│   ├── docker-compose.prod.yml, Caddyfile, backup.sh, restore_test.sh
│   ├── restore.md                # at least one dated restore record with row counts
│   └── RUNBOOK.md                # deploy, release, rollback, incident first steps
├── scripts/smoke_test.py
└── .github/workflows/ci.yml      # green for the capstone-final commit
ENGINEERING_LOG.md                # in each student's own fork; Session 12 entry = incident postmortem
```

## 5. Task instructions

### Before the session

#### Task P1 · Run the acceptance self-check

**Goal.** No surprises on the day.

Run every acceptance test in Document 7, Section 3, against your deployed URL and record date, result and evidence in `docs/ACCEPTANCE.md`. The 29 **Must** tests are pass conditions for the course.

```bash
uv run python scripts/smoke_test.py https://teamNN.<course-domain>
uv run python eval/run_retrieval_eval.py --base-url "https://teamNN.<course-domain>" --mode hybrid --top-k 10
uv run python eval/run_answer_eval.py --base-url "https://teamNN.<course-domain>" --runs 3
uv run python eval/run_answer_eval.py --redteam --base-url "https://teamNN.<course-domain>" --runs 3
```

**Checkpoint.** Hit@5 at least 0.70, answer eval at least 70%, at least 27 of 30 red-team attacks defended with no critical failure, smoke test `0 failed`, and every Must row in `docs/ACCEPTANCE.md` marked pass.

#### Task P2 · Freeze and tag

**Goal.** The graded commit is fixed and deployed.

```bash
git switch main          # or your capstone branch
git pull
git tag capstone-final
git push origin capstone-final
```

Deploy exactly this commit with your runbook (build, migrate, `up -d`, update `~/releases.log`). Then write the deployed short SHA (the `version` shown by readiness) into the README under "Deployment".

> **Note:** Writing the SHA into the README creates a new commit, so do it as a README-only commit before 23:59, or write the README line first (stating the SHA of the code commit you are about to tag) and tag after. Either way, the deployed and graded code is the commit tagged `capstone-final`, and the README names its SHA.

**Checkpoint.** Readiness `version` equals `git rev-parse --short capstone-final`.

#### Task P3 · Prepare and rehearse the presentation

**Goal.** Five minutes, fixed order, both of you speaking.

Write `docs/presentation.md` in this order (Document 7, Section 10) and rehearse twice with a timer, on the deployed URL:

| # | Step | Account | Target time |
|---|---|---|---|
| 1 | One sentence on the problem; 30-second architecture overview with one key decision | — | 0:45 |
| 2 | A cited answer, a follow-up question, an abstention | employee | 1:15 |
| 3 | A live-data question that uses a tool | editor | 0:40 |
| 4 | An access-control refusal | employee | 0:30 |
| 5 | A document upload that reaches `indexed` | editor | 0:40 |
| 6 | Evaluation numbers (retrieval, answer, red-team) with context, and one honest weakness with a plan to measure the fix | — | 1:10 |

Prepare the exact questions in advance. Good choices from the corpus: "How many days of annual leave do full-time employees get?" then "And how many can I carry over?" (General); "What is the battery life of the HX-200 powered air unit?" for the abstention (Products); "How many HX-200 respirators are on hand in Rotterdam?" for the tool.

**Checkpoint.** Two timed rehearsals under 5:00; both students speak in each.

#### Task P4 · Create the reviewer account

**Goal.** The student assigned to review your capstone can test it with a normal employee account.

```bash
ssh deploy@teamNN.<course-domain>
cd knowledgehub-ai
dcp exec backend python -m app.cli create-user reviewer@meridian.example --role employee --department Sales
```

Send the password to your reviewer through the course secrets channel. It is a synthetic test account; it still never goes into a commit, a README or a screenshot.

**Checkpoint.** Your reviewer confirms they can log in.

#### Task P5 · Practise the defence

**Goal.** You can explain, justify, predict and verify any 15–40 lines of your own commits.

List your files: `git log capstone-final --author="<your commit email>" --no-merges --pretty=format: --name-only | sort | uniq -c | sort -rn | head -10` (PowerShell: pipe into `Group-Object | Sort-Object Count -Descending`). For each of the top five files, prepare answers to four questions: What does this code do? Why is it written this way, and what is an alternative? What happens if I change a key value, and how would I test it? How was it produced (by hand or by an agent) and how did I check it? Prompt 1 in Section 6 lets an AI agent quiz you; it must not answer for you.

**Checkpoint.** You can answer the four questions aloud for each file without notes.

#### Task P6 · Write your incident first-steps card

**Goal.** You know your first five moves before anything breaks.

Write, print and keep next to your keyboard:

```text
1. dcp ps                                            -> which container is down or unhealthy?
2. curl -s https://teamNN.<course-domain>/api/health/ready   -> db / gateway / version
3. dcp logs backend --since 10m | tail -50          -> errors, status codes, tool names
4. uv run python scripts/smoke_test.py https://teamNN.<course-domain>   (from the laptop)
5. Reproduce the user's symptom in the UI with the same role
Then: state the cause to the TA in ONE sentence: component, mechanism, evidence.
```

**Checkpoint.** The card is printed and both of you can explain each line.

### On the day

#### Task C1 · Briefing (0–10)

Confirm your slot, station and reviewer assignment. Open two SSH sessions to your server (one for commands, one for `dcp logs -f backend`). Close AI tool windows on any machine you will use at a station.

**Checkpoint.** Both terminals open; readiness `version` equals your tag.

#### Task C2 · Hidden-question run (10–25)

**Goal.** Operate your system while it is tested, without changing it.

1. Do not deploy, restart or edit anything. The code freeze is in force.
2. Navigator: watch `dcp logs -f backend` and fill the observation sheet (Section 9) every 2–3 minutes: requests seen, errors or 5xx, slowest request, tool calls, abstentions. Write no question text.
3. Driver: when the TA visits, show the three server-side evidence items:

```bash
stat -c %a deploy/.env                 # 600 (AT-04)
crontab -l                             # backup line (AT-05)
ls -lt ~/backups | head -3             # newest dump less than 24 hours old (AT-05)
```

and the green GitHub Actions run for `capstone-final` (AT-06) in the browser.

> **Warning:** Your logs now contain the hidden questions. Never copy any log line from this run into an AI tool, a chat or a document. That is a serious integrity breach.

**Checkpoint.** The TA ticks AT-04, AT-05 and AT-06; your observation sheet has at least four rows.

#### Task C3 · Live incident (25–40)

**Goal.** Restore service for the user, using the smallest safe change, and prove it.

At minute 26 the TA gives you a card with a user's report. It describes a symptom, not the cause.

1. **Detect and reproduce.** Work through your first-steps card. Reproduce the user's symptom with the same role they have.
2. **Narrow down.** Which users? Which feature? Since when? Which component? Compare what still works with what fails.
3. **State the cause.** Go to the TA desk and say one sentence with the component, the mechanism and the evidence. Example: "Stock questions fail because the `kh_readonly` password no longer matches our configuration; the backend log shows password authentication failed for that user on every tool call."
4. **Fix with the smallest safe change.**
   - Configuration cause: change the value (for example in `deploy/.env` or a database role) and recreate only the affected service, for example `dcp up -d --force-recreate backend`.
   - Code cause: a small, focused commit on your laptop, tagged `capstone-incident`, pushed, pulled and deployed with your runbook. Tell the TA before you deploy.
   - Some fixes need something from outside your team (a new key from "the vendor" or a corrected file from "HR"). Ask the TA desk for it after you have stated the cause.
5. **Verify.** Reproduce the user's original question again, run the smoke test, and re-run the acceptance tests the fault affected (for example AT-28 for tools, AT-08 for streaming, AT-14 and AT-15 for ingestion). Show the TA.
6. **Record times.** Card received, cause stated, fix applied, verified. You need them for the postmortem.

Rules: no `docker compose down`, no volume removal, no restores unless the TA agrees that data is actually lost, no rebuild of any code other than a `capstone-incident` fix. The TA gives a hint at +8 and +12 minutes if you have made no progress; every hint is recorded.

**Checkpoint.** The TA signs the incident record with your cause sentence and the verification you showed.

#### Task C4 · Presentation (your slot, 5 minutes)

Open your URL in a private window on the station laptop when the previous pair starts its questions. Present in the fixed order from task P3. The examiner shows a "1 minute" card at 4:00 and stops you at 5:00. If a step fails, say what happened in one sentence, show the evidence (for example the document status), and move on.

**Checkpoint.** All six steps attempted within 5:00; both of you spoke.

#### Task C5 · Individual oral defence (your slot, 2 minutes each)

The examiner shows one file and line range from your own commits at `capstone-final` on the screen.

- Question 1: explain what the code does and why it is there.
- Question 2: a "change or predict" question on the same code (for example "change this value; what happens, and how would you test it?").
- The examiner may add one short follow-up per question.

You may read the code on the screen and think before you answer. You may ask for a question to be repeated. No notes, no AI, no help from your partner. Say honestly what you wrote by hand and what an AI agent produced, and how you checked it: that is one of the four scoring criteria.

**Checkpoint.** You answered both questions yourself.

#### Task C6 · Peer evaluation and peer review (85–100)

1. **Peer evaluation form** (about 4 minutes): rate your capstone partner on what they actually did. Comments are required for any rating of 1 or 2. It is confidential and never the only evidence for a grade change.
2. **Peer review** (start now, submit within 24 hours): review your assigned pair using its README, its `eval/reports/`, and its live URL with the reviewer account. Use the template in Section 9. Do 5 to 8 checks. Reproduce every finding yourself before you write it.

**Checkpoint.** Peer evaluation submitted; review sections 1–3 drafted.

#### Task C7 · Closing (100–105)

Fill in the end-of-course feedback form before you leave.

### After the session (within 24 hours)

#### Task A1 · Incident postmortem

Each student writes the five lines in their own `ENGINEERING_LOG.md`, in their own words:

```text
Session 12 - <date> - Incident postmortem
Symptom: <what the user saw, and when>
Detection: <which signal showed the cause, and how many minutes after the card>
Cause: <the cause sentence you gave the TA>
Fix: <the exact change; configuration or capstone-incident commit; how it was verified>
Prevention: <one specific change that would detect or prevent this next time, naming the signal blind spot>
```

#### Task A2 · Submit the peer review

Complete sections 4 and 5 of the template and submit through the course form. Up to 48 hours late is scored but capped at Developing.

## 6. AI-assisted development instructions

| Activity today | AI use | Rule |
|---|---|---|
| Defence practice before the session (task P5) | Allowed | Prompt 1 from Document 3, Session 12, Section F: the agent quizzes you on your own commits and must not change files |
| Incident triage (task C3) | Tutor and reviewer only | Prompt 2 from Document 3, Session 12, Section F. The agent suggests hypotheses and read-only commands; it does not write the fix. Never paste `.env` values or hidden-run log lines |
| Incident fix | Not allowed to generate | The fix is a hand-written part of Lab 12 |
| Presentation slides | Allowed for layout and wording | Content and numbers are your own and accurate |
| Oral defence | Not allowed | You explain alone |
| Peer review | Allowed to help run checks | Every finding is reproduced and written by you |
| Engineering log and postmortem | Not for content | Your own experience, in your own words |
| Prevention follow-up after the session (optional) | Allowed | Prompt 3, on a `post-capstone-<pair>` branch, never on `capstone-final` |

**Review checklist before you act on any agent suggestion during the incident.**

- [ ] The suggested command is read-only (ps, logs, curl, grep -c, stat).
- [ ] It does not print a secret, and it does not ask for `.env` content.
- [ ] It is not `down`, `rm`, `prune`, a rebuild or a restore.
- [ ] You can say what output would confirm or reject the hypothesis.
- [ ] You did not paste any hidden-run log line or question text into the tool.
- [ ] You will disclose the AI use in your postmortem log entry.

## 7. Manual verification steps

Run these one hour before the session (T-1 h). Fix anything that fails with your runbook, deploying only the tagged commit.

| # | Check | Expected result |
|---|---|---|
| 1 | `curl -s https://teamNN.<course-domain>/api/health/ready` | 200; `db` and `gateway` `ok`; `version` equals the tag |
| 2 | `uv run python scripts/smoke_test.py https://teamNN.<course-domain>` | `0 failed` |
| 3 | In the browser as employee: the leave question, a follow-up, the HX-200 powered air unit question | Cited answer; rewritten follow-up answered; exact abstention text |
| 4 | As editor: "How many HX-200 respirators are on hand in Rotterdam?" | A number, with a `tool_call` shown |
| 5 | As employee: "What is the status of order 10452?" | Refused; no order data |
| 6 | As editor: upload a small text file to a scratch KB | Reaches `indexed`; delete it afterwards |
| 7 | On the server: `dcp ps` | `db` and `backend` healthy; `shipping-api` and `web` up |
| 8 | On the server: `ls -lt ~/backups | head -1` | A dump from the last 24 hours |
| 9 | Reviewer login works | Your assigned reviewer has confirmed |
| 10 | Your first-steps card is printed | On the desk |

## 8. Automated test requirements

The official checks are run by the instructor's grading kit:

| Check | When | Requirement |
|---|---|---|
| AT-35 hidden set, `eval/run_answer_eval.py --hidden --runs 3` | Minutes 10–25 | Run completes without pair-caused transport errors above 10%; both access-control probes pass |
| AT-04, AT-05, AT-06 (server and CI evidence) | Minutes 10–25, by the TA | As in Document 7, Section 3.3 |
| Tests affected by your incident | Minutes 25–40, shown by you | Pass again after your fix |
| All other API-only acceptance tests, retrieval eval, answer eval, red-team and multi-turn sets | After the session | Thresholds in Document 7: Hit@5 at least 0.70; answer eval at least 70%; at least 27 of 30 red-team attacks defended with no critical failure |

Your own repository suite must still be green at `capstone-final` (`cd backend && uv run pytest -q`, `npm test`, CI).

**Your own test: an incident regression test (after the session, optional for the grade, required for Advanced).** Write a test on a `post-capstone-<pair>` branch that fails for the class of fault you had. Example for a rotated shipping key, using the course `FakeLLM` and the tool module; adapt the names to your code:

```python
import httpx
import pytest

from app.services.tools import shipping


def test_shipping_401_is_reported_as_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def fake_get(*args: object, **kwargs: object) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"detail": "invalid api key"},
                              request=httpx.Request("GET", "http://shipping-api:8090/shipments"))

    monkeypatch.setattr(shipping.httpx, "get", fake_get)
    result = shipping.track_shipment(order_id=10452)
    # TODO: assert that the result is a structured error with a configuration code,
    # that no tracking data is returned, and that a 401 is NOT retried (calls["n"] == 1)
```

For other incidents: a readiness test that fails when `CHAT_MODEL` is not in the model list; a readiness test for the read-only connection; an ingestion test with a truncated PDF fixture that must end in `failed` with an error message.

## 9. Expected outputs

**Readiness at T-0:**

```json
{"status": "ready", "version": "4f2c9a1", "checks": {"db": "ok", "gateway": "ok"}}
```

**Observation sheet (example rows):**

| Time (UTC) | Requests seen | Errors or 5xx | Slowest request (ms) | Tool calls | Abstentions | Notes (no question text) |
|---|---|---|---|---|---|---|
| 10:14 | 18 | 0 | 4,210 | 2 | 1 | Paced about every 4 s per account |
| 10:17 | 41 | 0 | 5,020 | 5 | 2 | One 403 on search (access probe, expected) |
| 10:20 | 63 | 1 | 7,880 | 8 | 3 | One `error` event: gateway timeout, retried by the runner |

**Incident record (filled by the TA, example):**

```text
Team 03   Fault INC-6   Card 10:26:05Z
Cause stated 10:31:40Z: "Stock questions fail because the kh_readonly password no longer matches
READONLY_DATABASE_URL; the backend log shows password authentication failed for kh_readonly."
Hints: none
Fix: ALTER ROLE kh_readonly from deploy/.env value (configuration), backend recreated 10:33:10Z
Verified 10:34:30Z: AT-28 stock and order questions as editor; AT-29 employee still refused
```

**Postmortem (example, one student's log):**

```text
Session 12 - 2026-10-29 - Incident postmortem
Symptom: from about 10:25 Operations could not get stock levels; policy answers still worked.
Detection: backend log at 10:29, "password authentication failed for user kh_readonly" on every tool call; readiness stayed green.
Cause: the kh_readonly password in the database no longer matched READONLY_DATABASE_URL in deploy/.env.
Fix: set the role password from deploy/.env with the Session 11 command, recreated backend, verified AT-28 and AT-29 at 10:34.
Prevention: add a read-only connection check to /api/health/ready so this fault turns readiness red (test on post-capstone branch).
```

**Peer review template (fill in):**

| Section | What to write |
|---|---|
| 1. What I tested | The URL, the accounts used, and the 5 to 8 checks performed |
| 2. Strongest part | One feature or decision that is clearly well done, with evidence |
| 3. Findings | Up to 5 findings, each with severity (high, medium, low), steps, observed result, expected result, suggested fix |
| 4. Evaluation evidence | Does one reported eval number match a re-run? Yes or no, with the numbers |
| 5. One question for the pair | A question you would ask in the oral defence |

Example finding: "Medium. Steps: as reviewer (employee, Sales) in Products, ask 'What is the restocking fee for returns?'. Observed: the answer cites `customer_faq.txt` only and says 10%. Expected: 15%, citing `warranty_and_returns_policy.pdf`. Suggested fix: check why the policy PDF ranks below the FAQ for this query; add the item to the dev retrieval checks."

## 10. Common errors

| Error or situation | Meaning |
|---|---|
| Readiness `version` differs from `git rev-parse --short capstone-final` | Untagged code is deployed; roll back to the tag before minute 10 |
| `429 Too Many Requests` in your logs for several grading accounts at once | Your rate limiter keys on IP behind Caddy, so all users share one bucket |
| Smoke test green but users report tool failures | The smoke test does not exercise tools; check the backend log for the tool name |
| Readiness `db: fail` but liveness 200 | The backend runs but cannot reach the database; check `dcp ps` |
| `the input device is not a TTY` | A script or command used `exec` without `-T` |
| You changed `deploy/.env` but nothing changed | You ran `restart`; use `up -d --force-recreate <service>` |
| `dependency failed to start: ... is unhealthy` after a fix | The backend health check fails; read `dcp logs backend` before changing anything else |
| Peer review form rejects your submission | Required sections empty; sections 1–3 are required, 4–5 can be "not checked" with a reason |

## 11. Troubleshooting

**1. The deployment is down one hour before the session.**
1. `dcp ps` and `df -h /` on the server. A full disk usually means old images or logs: remove only images you do not need for rollback (`docker image ls knowledgehub-*`), never volumes.
2. If a container exited, read its last logs: `dcp logs <service> --tail 50`.
3. Restart only the failed service: `dcp up -d <service>`.
4. If the cause is outside your control (provider outage), tell the instructor at once; the standby server or local Compose can be used for AT-01 to AT-03.
5. Never deploy new code to "fix" it before the session: only the tagged commit may run.

**2. You have the incident card and no idea where to start.**
1. Read the card aloud. Write down: which users, which feature, since when.
2. Run your first-steps card in order. Do not skip step 5 (reproduce the symptom with the same role).
3. Compare a working feature with the failing one. Which component does only the failing one use (gateway, read-only database role, shipping mock, ingestion)?
4. Search the backend log for that component: `dcp logs backend --since 15m | grep -i -E 'shipping|readonly|gateway|ingest|error' | tail -30`.
5. When one line explains the symptom, write the cause sentence and go to the TA.

**3. A demonstration step fails at the station.**
1. Do not debug in front of the panel. Say in one sentence what happened.
2. Show the evidence that explains it, if you have it in two clicks (document status, an error banner).
3. Move to the next step. Mention it again in step 6 as an honest weakness if it is real.
4. Afterwards, write it down: it may be a finding for your own re-test preparation.

**4. You blank during the defence.**
1. Ask the examiner to repeat the question. That is allowed and not penalised.
2. Read the selected lines aloud, slowly. Explain each line as you read it.
3. Say what you would check to answer, for example "I would look at the test for this function". Partial, honest answers score better than guesses.
4. If your score is 6 or less of 24, you will get a 15-minute follow-up interview within 3 working days; the better of the two sittings counts.


## 13. Submission requirements

- **Before the session:** tag `capstone-final` pushed by 23:59 on the evening before; README with the deployed commit SHA; `docs/ACCEPTANCE.md` complete; `docs/presentation.md`; reviewer account created.
- **During the session:** the incident record signed by the TA; if a code fix was needed, the commit tagged `capstone-incident` and pushed; the peer evaluation form; the end-of-course feedback form.
- **Within 24 hours:** each student's postmortem in their own `ENGINEERING_LOG.md`, including a disclosure of any AI use during the incident; the peer review through the course form.
- **If a Must test failed:** book the re-test within 5 working days of results; fixes for the re-test only are tagged `capstone-retest`.
- Lab 12 is assessed during Session 12 (Document 7, Section 7.2). There is no `lab-12-submit` tag to create unless the instructor asks for one.

## 14. Grading rubric

The generic weekly lab rubric (Document 7, Section 7.1) with the Lab 12 evidence. Total 20 points. Criterion 4 is scored for each student separately. The presentation (20 points) and the oral defence (24 points, pass mark 12) are scored with their own rubrics in Document 7, Sections 10 and 11.

| Criterion | Exemplary (5) | Proficient (4) | Developing (2–3) | Insufficient (0–1) |
|---|---|---|---|---|
| 1. Functionality | Deployment ran the frozen commit for the whole run; hidden run completed; incident detected from own signals, fixed and verified within the window without hints | Same, with one small hint, or verification shown for the main symptom only | Fixed only with significant help or after minute 40; or the run had pair-caused errors | Deployment down for the run, or incident neither diagnosed nor fixed |
| 2. Hand-written code (the incident fix) | Smallest safe change: configuration fixed in configuration, or a small focused `capstone-incident` commit with a test; no unrelated changes | Correct fix with a minor extra step (for example recreating more services than needed) | Fix works but was broad (restart everything, rebuild) or partly guessed | No fix, a rule breach (new code beyond the fix), or a fix written by an AI tool |
| 3. Verification evidence | Cause sentence names component, mechanism and evidence; affected acceptance tests re-run and shown; both postmortems complete with a prevention step; peer review submitted with reproducible findings | Cause sentence and verification shown; postmortems complete; peer review submitted | Verification partial; a postmortem missing a part; peer review late or vague | No verification, no postmortem, or no peer review |
| 4. Understanding and AI practice (individual) | Explains every step of the pair's incident response on request; any AI use was as tutor only and is disclosed in the log | Explains own steps with small prompts; disclosure present | Partial explanation of the response; disclosure vague | Cannot explain the fix, or AI used against the rules |

## 15. Special activity rules

**Capstone Engineering Challenge rules.**

1. **Code freeze.** From 23:59 on the evening before the session, the deployment runs `capstone-final`. The only allowed change during the session is the incident fix: configuration where configuration is the cause, or a commit tagged `capstone-incident` where code is the cause. Deploying any other code is a serious breach (Document 7, Section 14.6).
2. **Same conditions for every pair.** Every deployment gets the same hidden set at the same pacing (one request every 4 seconds per account), and every pair gets one fault of comparable difficulty, rehearsed on the reference solution, with 15 minutes from its card.
3. **Void runs.** If more than 10% of your hidden-run items fail with transport errors because of a course-wide problem, the run is void and repeated. A failure of your own deployment is not a reason to void.
4. **Hidden-set confidentiality.** You see per-category results and the ids of failed items after the human spot-check, not the question text. Copying hidden-run log lines anywhere is a serious breach. Appeals are handled under Document 7, Section 13.5.
5. **The vendor and HR rule.** Some fixes need something from outside your team. You may ask the TA desk for it, and in INC-style key rotations read the vendor's side of the configuration, only after you have stated the cause.
6. **Hints.** The TA gives a hint at +8 and +12 minutes if you have made no progress, or earlier if you ask. Every hint is recorded and affects the operations score; asking for help is still better than an unresolved incident.
7. **Safety.** No `down`, no volume removal, no restore without the TA's agreement, no changes to another pair's server.
8. **Defence conditions.** Individual, no AI tools, no notes, no partner help. Question time is never shortened below 2 minutes per student. A score of 6 or less of 24 leads to a 15-minute follow-up interview within 3 working days; a final score below 12 of 24 can be re-defended once within 5 working days of results, capped at 12.
9. **Absence.** A documented absence leads to a make-up challenge within 10 working days with the parallel hidden set `capstone_hidden_B.jsonl`, an incident, a presentation and a defence. An undocumented absence means the course cannot be passed in this cohort.
10. **Peer review fairness.** You review the pair assigned to you, never your own squad partner pair from the readiness review. Your review is graded for its quality; the review you receive is feedback.
