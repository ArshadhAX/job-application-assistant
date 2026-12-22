# Getting started if you are not a programmer

You do not need to write or understand code to use this project. You describe what you want in plain English and an
AI coding tool such as **Claude Code** reads the files, runs the commands and edits things for you. This guide covers how to
work with it safely.

## 1. Install the pieces
1. **Claude Code**: the desktop app (Windows/Mac) or the terminal version. See https://claude.com/claude-code. Sign in.
2. **Python 3.9+** from https://www.python.org/downloads/ (tick "Add Python to PATH").
3. **Git** from https://git-scm.com/downloads, and a free GitHub account if you want your own copy.
4. **Microsoft Word** on Windows (used to save CVs as PDF) and a **Google account** for the sheet.

Stuck on any of these? Ask Claude: "I'm on Windows and Python isn't recognised. Help me fix it."

## 2. Get the project and let Claude set it up
1. Download or clone the repo to a folder on your PC.
2. Open that folder in Claude Code.
3. Type: **"Set this project up for me."** Claude follows `CLAUDE.md`: it asks for your name, where your CVs are, which jobs
   you want, where you can work and which Google Sheet to use, creates the private files, and runs a first test.
4. Type: **"Track this site for me: https://..."** for each job board or employer you want to follow. See `sites/README.md`.
5. Read the questions properly. Your answers decide what goes on your CV.

## 3. Run it
- Type: **"Run today's job check."** Claude follows `DAILY_TASK.md`.
- To run every day, type: **"Schedule this to run every morning."** (see "Run it every day" in the README.)
- Prefer the terminal, without a web page? Read `docs/USE_IN_THE_TERMINAL.md`.
- To see your roles on a page of their own, type: **"Set up the web interface."** (Steps: `interface/README.md`.) To look at it with made-up data first, double-click
  `Start Demo.bat` in the `interface` folder.
- Always open the Google Sheet or the web interface and read each role before you send any application. The tool prepares drafts; you send them.

## 4. Habits that keep you safe
- **Check every CV and cover email yourself.** AI can sound confident and be wrong. The project has an automatic fact-check,
  but it is a safety net, not a replacement for you reading the text. You are the one who signs your name to it.
- **Never paste passwords, bank details or ID numbers** into the chat or into project files.
- **Keep the repository private** and leave `.gitignore` alone. It stops your CVs, contact details and job history being uploaded.
- **Use Git as an undo button.** Before a big change ask: "Commit what we have now." If something breaks: "Undo the last change."
- **Ask Claude to explain before it acts** when you are unsure: "What will this command do?" You can decline any permission prompt.
- **Make small requests.** One change at a time ("also look for team leader jobs") works better than a long list.
- **Say what is wrong in plain words** ("this CV says I have a degree and I don't"). You never need technical wording.
- **Back up the personal files** (`config.json`, `profile.md`, `DAILY_TASK.md`, `sites/sites.json`, `sites/seen.json`, `cvs/`, `interface/real/`). They are not in the repo.

## 5. Useful things to ask
- "Explain what this project does, in simple terms."
- "Track this site for me: https://..." (any job board or careers page; see `sites/README.md`)
- "Start me off with the free job boards."
- "Which sites am I tracking, and are they all working?"
- "Why did this job score 55%?"
- "This site stopped finding jobs. Find out why."
- "Show me everything that changed today and let me approve it."
- "What would break if I moved this folder?"

## 6. When it goes wrong
- Copy the error message and paste it to Claude: "I got this error. Fix it."
- If a site changes its page, the daily report says that it could not be read. Ask: "Check this site again and fix it."
- If the sheet stops updating, check that the Google Sheets connector is still switched on in Claude, then ask Claude to rerun.

## 7. Tips for AI coding tools in general
- Give them a file of standing instructions (here, `CLAUDE.md`); it is how the tool remembers your rules between sessions.
- Start from a working example and change it slowly rather than asking for a brand-new system in one go.
- Ask the tool to test what it built, and ask what it could not check.
- Treat output as a draft from a fast assistant, not as a verified fact.
