# R.A.Y.A Autonomous Evolution V1

The source worker starts off. It operates on a trusted Git checkout at HEAD. It never switches the working branch, stages owner files, installs a proposal or merges it. Keep the checkout under the owner's control. A person with write access to the host runner or its policy can change what the service executes.

## Windows

Use Python 3.12 with Tk, Git, Ollama on loopback and a default WSL Ubuntu distribution with /usr/bin/python3 and libseccomp.so.2. Run from the checkout root under the same Windows account as the HUD. A fresh environment can be prepared with the following commands.

```powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -e .
wsl.exe --exec /usr/bin/python3 -c "import ctypes; ctypes.CDLL('libseccomp.so.2')"
ollama list
& $py -m raya.autonomous status
& $py -m raya.autonomous start --level 4 --targets weather
& $py -m raya.autonomous once
& $py -m raya.autonomous status
& $py -m raya hud
```

The owner may set RAYA_PROFILE to a private directory outside Git before starting any process. The CLI and HUD share the same default profile. Use an installed local qwen2.5-coder:1.5b, qwen2.5-coder:7b or qwen3:4b. The default 2048 MiB model file admission limit favors the smaller coder. The worker checks the local catalog, reported context and success history by task. A remote Ollama entry or unknown model is ineligible. Existing interactive Gemini and OpenRouter connections retain separate reviewed admissions. OmniRoute and RAYA Brain have no verified autonomous route.

| Code level | Authority |
|---|---|
| 0 | Stop |
| 1 | Analyze committed files and run baseline probes |
| 2 | Test a bounded repair, retain the candidate in the profile |
| 3 | Permit authorized feature work and create local proposal refs |
| 4 | Generate scoped tasks and prepare PR descriptions. Remote operation needs separate repository authorization |

The constraints above apply to the new code worker. Existing Studio cache permissions stay separate. Studio emergency stop invalidates an active grant. Open Studio → Evrim merkezi → Otonom geliştirme. Double-click a row for evidence. Start waits for one idle cycle. The CLI start command records consent. The once command immediately runs the highest-priority permitted task, bypassing only the idle wait. Use the following optional installation for unattended progress after login.

```powershell
.\tools\autonomy_task.ps1 -Action Install -Python $py
.\tools\autonomy_task.ps1 -Action Status
& $py -m raya.autonomous pause
& $py -m raya.autonomous start --level 3 --targets weather lines --cpu 75 --threads 2 --free-mb 1024 --memory-mb 2048 --disk-mb 1024 --seconds 300 --tokens 8192 --idle 180 --interval 360
& $py -m raya.autonomous stop
.\tools\autonomy_task.ps1 -Action Remove
```

The visible scheduled task runs at login and checks every five minutes while the owner is signed in. SQLite stores the next due time, queue, lease, attempts, reserved and reported tokens, candidates and outcome history. Each tick handles one target. The next queued task is eligible after five minutes. The regular interval is in minutes. Restart with the same level, scope and revision to resume. A stale lease expires after the time budget plus 90 seconds. A fully failed attempt budget stays closed for that revision. An interrupted request consumes a reservation even if no response came back.

CPU percentage, free RAM, free disk and model file size are admission thresholds. Ollama thread and context settings are request parameters. They cannot cap the total GPU or RAM of an independently running server. Idle, stop and deadline checks are cooperative between steps. An in-flight request can take until transport timeout to finish. Seccomp runs each function with no open or socket access, 160 MiB address space, 2 CPU seconds and 64 KiB file limit. The host compares results twice. The Git index is temporary and publication uses a new proposal ref. Inspect and undo locally with the job ID from status.

```powershell
$id = "8c162b41d8ef4f7094f3e3db39543acf"
git show "proposals/$id"
# Use only for your own job and its original profile if you want to discard it
& $py -m raya.autonomous rollback --id $id
```

Rollback refuses a checked-out or moved ref. It does not delete remote PRs. A reviewer can close a draft and delete its remote branch in GitHub.

## What can change

The enrolled surface consists of the real REACTOR weather condition formatter, the percent repair fixture and the nonblank line feature fixture. Only these function bodies are eligible. Host contracts, tests, policy, credentials, routing, dependencies and workflows are outside model control. The [Open-Meteo code table](https://open-meteo.com/en/docs) informs the HUD category probes. The impact graph finds potentially affected files. Per-change tests are scoped function probes. Full application tests are run separately on trusted host code. Other defects require a reviewed contract expansion.

The reference collector can use reviewed official-doc topics weather and python-strings, existing pinned open-source interface inventories and local fault counts. Only fixed terms and numeric signals influence the worker. The profile stores failed test examples, latency, usage and verified syntax patterns for reuse. No model weights are trained.

## GitHub Actions

The workflow must reach the reviewed default branch before scheduling or dispatch. It is inert until repository-level RAYA_LEVEL is 4. It accepts only the public alperentaskin18-hash/RAYA-Core repository on standard hosted Ubuntu. The [GitHub compute exemption](https://docs.github.com/en/billing/concepts/product-billing/github-actions) avoids a private-minute balance assumption. The worker checks repository visibility again, caps workflow runs at six per UTC day, refuses reruns and uses no artifact uploads. A skipped schedule event can still appear in Actions. A concurrency group serializes cloud jobs. Per-revision target refs prevent duplicate published proposals. Local and remote leases are separate. Use disjoint scopes to avoid duplicate analysis when both are active.

1. Review the workflow and restrict the raya-evolution environment to the trusted default branch. Permit Actions to create PRs in repository settings. Keep main protected.
2. Configure [Workload Identity Federation](https://cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines) with GitHub issuer, repository ID, owner ID and trusted workflow/ref conditions. Grant the federated identity permission to impersonate only a reader service account. It needs API Keys lookup and Cloud Billing getBillingInfo access on the chosen unbilled project. Set RAYA_WIF_PROVIDER, RAYA_READER and the numeric RAYA_PROJECT as variables. Store RAYA_GEMINI_KEY only as an environment secret, restricted to the Gemini API. Never copy a Windows vault.
3. Set RAYA_TARGETS to a space-separated scope, default weather. Set RAYA_LEVEL to 4 for manual dispatch. The remote route requires matching key ownership, disabled billing, no billing account and a usable [Gemini 3.1 Flash-Lite free tier](https://ai.google.dev/gemini-api/docs/pricing). No fallback or quota retries. Google can process disclosed excerpts under its free-tier terms.
4. Inspect the Actions summary and draft PR. Set RAYA_SCHEDULE to enabled only when ready. The default schedule runs at minute 17 every six hours UTC. Change the reviewed cron expression for a different frequency. Clear RAYA_SCHEDULE to disable scheduled jobs and RAYA_LEVEL to disable dispatch too. Cancel active jobs in Actions.
5. Enable networking in RAYA and opt in to GitHub sync in the panel. On HUD startup and panel opening it reads the last ten public workflow states and matching bot PRs among the latest 50 PRs with a ten-minute cache. No GitHub credential is required. Detailed remote measurements remain in the Actions summary.

## Evidence

[Local receipts and Git diff](evidence/evolution/autonomous-v1.json) include two earlier failed builds and the successful run on 511e738. The successful model response supplied the changed condition. The host selected the permitted target, derived the failed input from the contract and validated the edit. The proposal commit is 9c16c5a. The test profile was stopped. The proposed change remains separate for review. This evidence does not cover a real GitHub deployment, Task Scheduler reboot, arbitrary source rewriting or distributed locking.

```powershell
& $py -m unittest discover -s tests -v
& $py tools/verify_package.py
```
