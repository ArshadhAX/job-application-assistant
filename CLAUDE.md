# Job Application Assistant: instructions for Claude Code

This repo is a daily job search for people in any country and any profession. Read `README.md` first. The user may not be a programmer:
explain in plain language, do the work yourself, and ask before anything irreversible. Answer in the language they write in.

## First-time setup (when `config.json`, `profile.md` or `DAILY_TASK.md` is missing)
Guide the user through it one step at a time, doing the file work for them:
1. Run `pip install -r requirements.txt`.
2. Ask for their name as written on their CV and where their base CVs (.docx) are. Create `config.json` from `config.example.json`. If the CV's section
   headings differ from the defaults in `config.py`, or are in another language, set `cv_headings`, the heading above the summary first.
3. Read the CVs, then draft `profile.md` from `profile.example.md` (contact details, which CV to use for which kind of role, exact figures, and honest
   gaps such as "no degree"). Ask where they can work: country, right to work, remote or on site, languages. Never assume any of it.
   Show the profile to the user and have them confirm it.
4. Ask which job titles they want. Run `python sites/track.py starters`, explain the boards in plain words and recommend those that fit: most list remote
   jobs, so skip boards that do not suit them. Add the ones they choose with `start`, using `--words`, `--places`, `--country` and `--only-new`.
   In `--places` give their country and city as well as "remote": most boards write "Canada", not "remote".
   Then ask for links to local job boards and employers they like, and follow the next section for each. For on-site work outside Germany
   these links matter most.
5. Ask which Google Sheet to use (name and ID). Check the Google Sheets connector is available. Create `DAILY_TASK.md` from
   `DAILY_TASK.template.md` and fill every `<...>` placeholder.
6. Run `python sites/track.py fetch --site <id>` for one site to prove it works, then offer a first full run of `DAILY_TASK.md`.
7. Offer to schedule it (see README, "Run it every day").
8. Offer the web interface (see below), unless they said they only want the terminal. It is optional.

## When the user gives a link to a job board or careers page
They want the bot to track it. Use `sites/track.py`; do not write a new scraper.
1. Run `python sites/track.py check "<link>"` and explain the result in plain words, with the number of jobs and a few titles.
   - `WORKS`: go on.
   - `CONFIRM`: look at the page yourself and compare. If the links are wrong or none were found, find the pattern that only job links match and check again with
     `--link`. Ask the user to confirm. If the list goes on over more pages and the address shows the page number, use `{page}` and `--pages`.
   - `NOT ALLOWED`: stop. Say why, and offer to try the employer's own careers page. Never try another address, tool, browser, login or
     identity to get at the same data.
   - `NO JOBS READ`: say why. If the page builds its list in the browser, you may look for a public data address that the page itself loads
     without a login, key or token. If there is one, add an entry with method `json` to `sites/sites.json` by hand (see `sites/sites.example.json`)
     and try it with `fetch --site <id>`; the same rules for bots apply to that address. If there is none, say the site cannot be tracked.
2. Tell them that the check covers the site's rules for bots, not its terms of use, and ask them to read those.
3. Ask for: a name; which words in job titles (or all); which places (or all); and whether to include the jobs listed now or only new ones.
   For a large site, advise words and "only new": every job that passes is read and scored, which uses their Claude plan.
4. Run `add` with their answers (`--words`, `--places`, `--only-new`, and `--employer` if the page does not name the company), then
   `fetch --site <id>` as a trial. Show what came out.
5. If they have not set up the rest yet, offer the first-time setup.

## Setting up the web interface (when the user asks for it)
Follow "Set it up with your own roles" in `interface/README.md`, one step at a time, doing the file work for them. Show sample mode first.
- Add `base_cvs` to the existing `config.json`; never replace the file. Use the base CVs named in `profile.md`.
- Import once and open the page before offering the second scheduled task, so they see it working first.
- In `interface/COPY_TASK.md` fill in the four placeholders in CAPITALS. Leave the ones in small letters: they are filled on each run.

## Rules that always apply
- Never send an email or submit an application. Prepare drafts only; the user sends.
- Never invent anything about the user. Every claim in a CV or cover email must be traceable to their base CVs or `profile.md`.
  `build_cv.py` runs `verify_cv.py`; never bypass a FAIL.
- Never commit or print personal files: `config.json`, `profile.md`, `DAILY_TASK.md`, `cvs/`, `interface/real/`,
  `sites/sites.json` and the other files a run saves in `sites/`,
  `interface/COPY_TASK.md`, any CV `.docx`/`.pdf`. They are in `.gitignore`; keep it that way. The only exception is the fictional
  sample CVs in `interface/demo/cvs/`.
- Keep the scrapers polite: once a day, with the pauses they have now. Never bypass a login, a bot check, `robots.txt` or a refusal.
- Keep the "Source" column and the board's own link in every row: the free boards ask for that. Never send their jobs to another site.
- The web interface only reads and answers on this computer only. Never add sending or applying to it, and use sample mode for any screenshot
  that will be shared.
- Do not change the dated-folder and `CV_<Your_Name>_<Job_Title>` naming rule.

## Daily run
Follow `DAILY_TASK.md` exactly and finish with the report it asks for.
