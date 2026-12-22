# Job Application Assistant

A daily job search for anyone, in any country. It checks the job boards and careers pages **you** choose, scores each new job against your CV,
logs the matches in a Google Sheet, and for strong matches prepares a tailored, fact-checked CV and a cover email for you to review and send.

- **Start at once** with four free job boards that are ready to use.
- **Add any site:** give Claude a link to a job board or a company's careers page. It checks whether a bot can read it, and sets it up.
- **You stay in charge.** It never sends an email or applies for you.

**Want to look first?** With only Python installed, run `python interface/server.py --demo --open` to see it with fictional sample data.

![The web interface with sample data](docs/images/interface-roles.png)

## Start here

1. Get the files: `git clone <this repo url> job-assistant`, or download them as a ZIP from GitHub and unpack it.
2. Open the folder in [Claude Code](https://claude.com/claude-code).
3. Type **"Set this project up for me."** Claude asks about your CV, the jobs you want and where you can work, and does the rest.
4. Type **"Track this site for me: https://..."** for every job board or company you want to follow.
5. Type **"Run today's job check."**

New to tools like this? Read [docs/GETTING_STARTED_NON_CODERS.md](docs/GETTING_STARTED_NON_CODERS.md).

## The job boards that are ready to use

They are free, need no account or key, and offer their jobs to outside tools.

| Board | What it covers |
|---|---|
| [Himalayas](https://himalayas.app) | Remote jobs worldwide: the newest 20 for each of your words, for your country if you like |
| [Jobicy](https://jobicy.com) | Remote jobs worldwide, searched by your words |
| [Remote OK](https://remoteok.com) | The newest 100 remote jobs, mostly in technology |
| [Arbeitnow](https://www.arbeitnow.com) | The newest 600 jobs in Germany and nearby countries, on site and remote, many of them in German |

**For on-site jobs near you, add local sites.** Most free boards that welcome bots list remote jobs, so give Claude links to the job boards of your
country and the careers pages of employers near you. [sites/README.md](sites/README.md) says which kinds of site work.

The boards ask for a link back and a mention of their name, so each row in your sheet keeps both. Their jobs are for your own search:
do not republish them.

## What it does each day

| Stage | What happens | Done by |
|---|---|---|
| 1. Fetch | Reads your sites, keeps the titles and places you asked for, and drops what it has seen before | `sites/track.py` |
| 2. Score | Rates each job 0-100% against your best-matching CV, from the full advert | Claude |
| 3. Log | Adds every job of 50% or more to a new dated tab in your Google Sheet | Claude + Google Sheets connector |
| 4. Tailor the CV | For 60% or more: new headline, summary and reworded bullets, saved as `.docx` and `.pdf` | `build_cv.py` + Claude |
| 5. Fact-check | Compares the tailored CV with yours and fails on changed dates, invented numbers or leftover placeholders | `verify_cv.py` |
| 6. Cover email | Drafts a short email using only facts from your CV, with the address if the advert gives one | Claude |

## Requirements

- Python 3.9 or newer, and `pip install -r requirements.txt`
- A paid [Claude](https://claude.com/claude-code) plan, with the **Google Sheets** connector on
- A Google Sheet you own (empty is fine)
- For tailored CVs: Windows with Microsoft Word, which makes the PDF. Everything else is plain Python, but has only been tested on Windows
- Your CV as a `.docx` in a simple layout: name, headline line, a summary heading with one long paragraph, then skills, experience and education

**Your CV uses other headings, or another language?** List its headings as `cv_headings` in `config.json`, the one above your summary first.

## Set it up by hand

Claude does this for you if you ask. Otherwise create your private files (all git-ignored):

1. `config.example.json` to `config.json`: your name exactly as on your CV, and your CVs under `base_cvs`.
2. `profile.example.md` to `profile.md`: contact details, which CV to use when, **where you can work**, exact figures you may quote, and your gaps.
3. `DAILY_TASK.template.md` to `DAILY_TASK.md`: replace the `<...>` placeholders.
4. Choose your sites:

```bash
python sites/track.py starters
python sites/track.py start all --words "nurse,carer" --places "canada,remote" --country CA
python sites/track.py check "https://careers.example.com"
python sites/track.py add "https://careers.example.com" --name "Example Careers" --words "nurse,carer"
```

## Use it

| You want | Read |
|---|---|
| The terminal only, results in Google Sheets | [docs/USE_IN_THE_TERMINAL.md](docs/USE_IN_THE_TERMINAL.md) |
| The Claude desktop app, results in Google Sheets | "Run it every day" below |
| A web page for your roles as well | [interface/README.md](interface/README.md) |

### Run it every day

Create a scheduled task in the Claude desktop app that runs every morning with this prompt:

> Follow the instructions in `<path to repo>\DAILY_TASK.md` exactly, and report the result.

The task only runs while the Claude app is open on your PC. Pick a time that is not exactly on the hour: it is kinder to the job boards.

On Windows you can also use Task Scheduler with `.\schedule_daily.ps1 -Time 08:10`. That script is untested, and unattended runs refuse anything you
have not allowed before, so first follow step 5 of [docs/USE_IN_THE_TERMINAL.md](docs/USE_IN_THE_TERMINAL.md).

## The Google Sheet

One tab per day, newest first, with these columns:

`Date found | Job ID | Title | Employer | Source | Location | Closing date | Match % | Why it matches | Link | Tailored CV | Send CV to | Email subject | Cover email | Job requirements`

Jobs scoring 50-59% are listed for information only.

## How the truthfulness check works

Tailoring is limited to the headline, the summary and the bullets you choose to reword. `verify_cv.py` then:

- **fails** if your name, contact line, job titles and dates, education or section headings changed;
- **fails** if a number, percentage or year appears that is not in your CV;
- **fails** on leftover `[add ...]` / TODO placeholders;
- **warns** about capitalised words (tools, employers, platforms) that are not in your CV, and doubled words.

It is a safety net, not a substitute for reading the text. In a CV that is not in English it recognises dates and education only by their years, and
the check for capitalised words is weaker, so read those with extra care.

## Project layout

```
sites/                  the job boards and careers pages (track.py, starters.json, guide, tests)
build_cv.py             tailored CV (.docx + .pdf) from a JSON spec
verify_cv.py            fact-check a CV / cover email against your CV
test_cv.py              tests for both, with fictional CVs
docx_to_pdf.ps1         .docx to .pdf with Word
config.py               settings loader
DAILY_TASK.template.md  the instructions the scheduled Claude task follows
profile.example.md      template for your private profile
config.example.json     template for your private settings
examples/               example CV spec
interface/              web interface for your roles (sample mode included)
CLAUDE.md               instructions Claude Code follows in this repo (setup + rules)
schedule_daily.ps1      register a daily Windows task (untested)
docs/                   guides: non-programmers, terminal only
```

## Limitations

- Sites that need a login, check for humans or ask bots to stay away (such as LinkedIn) cannot be tracked. The bot never tries to get round that.
- You are responsible for each site's terms of use. The bot follows `robots.txt`, but terms can say more.
- If a site changes its page, the daily report says that it could not be read.
- Adverts that are only an image cannot be read by the script. Claude scores those from the title.
- PDF export needs Word. On another system, swap `to_pdf()` in `build_cv.py` for another converter; this has not been tested.
- Scoring and cover emails are written by Claude. Review every row before sending anything.

## Licence

[MIT](LICENSE): use, change and share it, as long as you keep the licence text with it. It covers this project's code, not the job boards or their adverts:
see [their conditions](sites/README.md#start-with-the-free-boards). The sample CVs use the Open Sans font (Apache License 2.0).

## Privacy

Your CVs, profile, settings, site list and job history stay on your computer, apart from what Claude reads and what goes in your own Google Sheet.
They are in `.gitignore` and must stay out of the repository.
