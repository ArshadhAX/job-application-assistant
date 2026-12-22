# Track any job board or careers page

Found a job board, or a company you would like to work for? Give Claude the link. It checks whether a bot can read the page, and if so,
the page joins your daily job check. It works for sites in any country. For some, Claude has to work out first which links are jobs.

## Start with the free boards

These four offer their jobs to outside tools, need no account or key, and are ready to use:

| Id | Board | What it covers |
|---|---|---|
| `himalayas` | Himalayas | Remote jobs worldwide: the newest 20 for each of your words, for your country if you like |
| `jobicy` | Jobicy | Remote jobs worldwide, searched by your words |
| `remoteok` | Remote OK | The newest 100 remote jobs, mostly in technology |
| `arbeitnow` | Arbeitnow | The newest 600 jobs in Germany and nearby countries, on site and remote, many of them in German |

Ask Claude **"Start me off with the free job boards"**, or run:

```bash
python sites/track.py start all --words "nurse,carer" --places "canada,remote" --country CA
```

Each board has conditions. This is our reading in December 2026, not legal advice, so read the terms yourself:

| Board | Conditions |
|---|---|
| [Himalayas](https://himalayas.app/terms) | Keep its links unchanged, name it as the source, and do not pass its jobs on |
| [Jobicy](https://jobicy.com/terms) | Credit it and keep its links. At most one automatic check an hour, and not exactly on the hour |
| [Remote OK](https://remoteok.com/legal) | Link back to it wherever you show its jobs. Its terms do not mention bots or AI |
| [Arbeitnow](https://www.arbeitnow.com/terms) | Personal, non-commercial use only, with a link back. Its terms limit copying from the website and do not say whether that covers its free job feed |

## Add any site

In Claude Code, in the repo folder, type:

> Track this site for me: https://careers.example.com

Claude then:

1. checks the link and shows you the jobs it can read, so you can compare them with the page;
2. asks what to call the site, which job titles and places you want, and whether to include the jobs already listed or only new ones;
3. adds the site and does a trial run;
4. from then on, your daily job check reads it too.

You can track as many sites as you like. To see or change them, ask "Which sites am I tracking?" or "Stop tracking Example Careers."

## Which sites work

| Kind of site | Works? |
|---|---|
| Careers pages run on **Greenhouse, Lever or Ashby** (many technology companies) | Yes, including when they are part of the company's own website |
| Sites with a jobs **feed** (RSS or Atom) | Yes |
| Pages that list jobs as **plain links**, or publish job details for search engines | Usually. You confirm the list first |
| Pages that build their list **in the browser** | Only if the site has a public data address that Claude can find |
| Pages behind a **login**, or that check that you are human | No |
| Sites that **ask bots to stay away**, such as LinkedIn | No |

When a site says no, the bot stops there and does not look for a way round it. Often the same job is on the employer's own careers page:
try that link instead.

**You are responsible for the site's terms of use.** The bot follows the site's rules for bots (`robots.txt`), but the terms can say more.
Read them before you track a site. The bot is meant for your own job search, once a day.

## Without Claude

The checking and fetching need only Python. Scoring, CVs and emails need Claude.

```bash
python sites/track.py check "https://careers.example.com"
python sites/track.py add "https://careers.example.com" --name "Example Careers" --words "nurse,carer" --places "remote,toronto"
python sites/track.py list
python sites/track.py fetch --site example-careers
python sites/track.py remove example-careers
```

- `--words` keeps titles with at least one of the words. `--places` does the same for places; adverts open to anywhere or to a whole region
  (such as Europe), or that name no place, are kept. Give your country as well as "remote": many boards write "Canada", not "remote".
  Use the words the adverts use: `krankenpfleger` for adverts in German.
- `--only-new` skips the jobs that are listed today.
- `--pages 3` reads three pages, if the address holds `{page}` where the page number goes.
- `fetch --site` is a trial and saves nothing to your list. The daily task runs `fetch --mark`.

## If something goes wrong

| What you see | What it means |
|---|---|
| Many "new" jobs every day from one page | Some pages show a changing selection of jobs. Track the site's full list or its feed instead. |
| `RESULT: NOT ALLOWED` | The site does not want bots on that page. Try the employer's own careers page. |
| `RESULT: NO JOBS READ` | No jobs were found in the page. The line below says why. |
| `RESULT: CONFIRM` with the wrong links | Ask Claude to find the right link pattern, or give it with `--link`. |
| `PROBLEM ... the page may have changed` | The site listed jobs before and none now. Check the page. If it has moved or changed, remove the site and add it again. |

Your list (`sites.json`) and everything a run saves here are private and git-ignored. `sites.example.json` shows what an entry looks like.
