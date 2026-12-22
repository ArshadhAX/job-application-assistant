# Use it in the terminal only

You do not need the web interface. Without it, the bot does everything it always did: it finds the jobs, scores them, makes the CVs and drafts
the emails, and you read the results in your Google Sheet. Ignore the `interface` folder and the `base_cvs` setting; nothing else depends on them.

This guide uses Claude Code in a terminal (the CLI) instead of the desktop app. The commands are for Windows PowerShell.

## 1. Install Claude Code and sign in

```powershell
irm https://claude.ai/install.ps1 | iex
```

Open a new terminal and check it with `claude --version`. You need a paid Claude plan. Sign in with your **claude.ai account**, not an API key:
the Google connectors only appear with that sign-in.

You also need Python and Microsoft Word, as listed in the [README](../README.md#requirements).

## 2. Connect Google Sheets

Connect **Google Sheets** in your Claude account's connector settings. Then start Claude Code in the repo folder and type `/mcp`:

```powershell
cd C:\path\to\job-assistant
claude
```

Google Sheets should be in the list. If it is missing, type `/status` to see how you are signed in, then `/login` and choose your claude.ai account.

## 3. Set the project up

In that same window, type:

> Set this project up for me. I only want to use it in the terminal, without the web interface.

Claude asks for your name, CVs, the jobs you want, where you can work and your sheet, and creates your private files.

## 4. Run it each day

```powershell
cd C:\path\to\job-assistant
claude "Run today's job check."
```

Claude asks before it runs commands or writes to your sheet. When it finishes, it reports how many jobs it scanned and added.
Useful things to type next:

- "Track this site for me: https://..." (see [sites/README.md](../sites/README.md))
- "Show me today's matches of 60% or more, best first."
- "Show me the cover email for the first one."
- "What did you change in the CV for the second one?"

Your CVs are in `cvs\<date>\`. Read each CV and email yourself, then send them yourself: the bot never does.

## 5. Run it without watching (optional)

```powershell
claude -p "Follow the instructions in DAILY_TASK.md exactly and report the result."
```

With `-p`, Claude cannot stop to ask you. Anything that would need your approval is **refused**, so the run may end without adding any jobs.
To prepare for it:

1. Do step 4 at least once. When Claude asks about the bot's own scripts and the Google Sheets tools, choose the option that does not ask again.
   Read each request first, and only allow what the bot needs.
   The run uses `python sites/track.py fetch --mark`,
   `python sites/track.py advert <link>`, `sites/latest.json` and `sites/ads/`.
2. Run the `-p` command above by hand, then check the report and your sheet.
3. Only when that works, schedule it with `.\schedule_daily.ps1 -Time 08:10`. See the README for how to test it. The PC must be on at that time.

Do not use a mode that skips all permission checks. The bot reads adverts written by strangers, and those checks protect you.

Unattended runs have not been tested by this project yet, so check the first few yourself.

## Without Claude

These scripts run on their own. Scoring, tailoring and writing emails need Claude.

| Command | What it does |
|---|---|
| `python sites/track.py starters` | Lists the free job boards that are ready to use |
| `python sites/track.py start all --words "nurse,carer"` | Tracks them |
| `python sites/track.py list` | Your sites, and how the last run went |
| `python build_cv.py <spec.json>` | Builds a tailored CV from a spec, then fact-checks it |
| `python sites/track.py check <link>` | Says whether a job site can be tracked, and shows its jobs |
| `python verify_cv.py <base.docx> <tailored.docx>` | Fact-checks a CV |

New jobs are saved in `sites/latest.json`. More commands are in [sites/README.md](../sites/README.md).

## Want the web interface later?

Nothing is lost. Follow [interface/README.md](../interface/README.md) at any time; it reads the same Google Sheet.
