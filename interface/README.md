# Web interface

A page on your own computer for reading the morning's roles: what each job asks for and how your CV compares, the draft email,
the tailored CV, and what the last runs did. It works on a computer screen and at phone width.

![Roles, in sample mode](../docs/images/interface-roles.png)

## Try it with sample data

You need Python and nothing else: no Claude, no Google account, no CV. (Tested on Windows with Python 3.11, 3.13 and 3.15.) Double-click `Start Demo.bat`, or run:

```bash
python interface/server.py --demo --open
```

It opens http://127.0.0.1:8478/. Every company, person and contact in the sample is fictional, and the page says "Sample data" at the top.
Use this mode for screenshots.

## Set it up with your own roles

**The easy way:** open the repo folder in Claude Code and type **"Set up the web interface."** Claude follows these same steps and asks you
for what it needs. To do it yourself, work through the steps below. Run every command from the repo folder, the one that holds `config.py`.

### Before you start

- The bot itself is set up as in the [main README](../README.md): you have a `config.json`, a `profile.md` and a `DAILY_TASK.md`.
- It has run at least once, so your Google Sheet has a tab named with a date, such as `2026-11-11`.

### Step 1. Install the requirements

```bash
pip install -r requirements.txt
```

### Step 2. Tell it where your base CVs are

Open `config.json` and add `base_cvs`, with the same CVs you listed in `profile.md`:

```json
{
  "name": "Jane Doe",
  "base_cvs": [
    "C:/Users/Jane/Documents/CVs/CV_Marketing_Manager.docx",
    "C:/Users/Jane/Documents/CVs/CV_Product_Marketing.docx"
  ]
}
```

- Write the paths with forward slashes (`/`), as above. Single backslashes break the file.
- Keep your own `name`. Mind the comma before `"base_cvs"`.
- An entry can also be a folder, as long as it holds only base CVs and no cover letters.

### Step 3. Bring your sheet in

1. Open your sheet in Google Sheets and choose **File, Download, Microsoft Excel (.xlsx)**.
2. Run this with the path of the downloaded file:

```bash
python interface/import_sheets.py --sheet "C:/Users/Jane/Downloads/My Job Matches.xlsx"
```

It should end with `RESULT: IMPORTED`. The first import takes the last 14 days. Later ones keep that start date, so your history builds up.

### Step 4. Open it

Double-click `Start Assistant.bat` in the `interface` folder. Your browser opens http://127.0.0.1:8477/.
Keep the black window open while you use the page; closing it stops the interface.

You now have your roles, draft emails, CV checks and statuses. Requirements say "Not checked against your CV yet" until step 5 has run.
After each new daily run, repeat step 3 and reload the page, or let step 5 do it for you.

### Step 5. Let Claude refresh it every morning (optional)

This second scheduled task copies the sheet and compares each requirement with your CVs, which adds the ticks. It uses your Claude plan.

1. In Claude, connect **Google Drive**. The task uses it to download the sheet.
2. Copy `interface/COPY_TASK.template.md` to `interface/COPY_TASK.md` and replace the four placeholders in CAPITALS: the sheet's name and ID,
   the path of the repo folder, and the name of your daily job check task. The ID is the long code in the sheet's web address,
   between `/d/` and `/edit`. Leave the ones in small letters, such as `<status>`: Claude fills those in on each run.
3. Create a scheduled task in the Claude desktop app, about an hour after your daily job check, with this prompt:

   > Follow the instructions in `<path to repo>\interface\COPY_TASK.md` exactly, and report the result.

4. Run it once by hand and approve what it asks for, so it does not stop to ask in the morning. Then reload the page.

The task only runs while the Claude app is open on your PC.

## If something does not work

| What you see | What to do |
|---|---|
| `python` is not recognised | Install Python from python.org and tick "Add Python to PATH", then open a new window. |
| `No module named 'docx'` | Run step 1 again. |
| "config.json could not be read" | A comma, quote mark or backslash is wrong. Compare the file with step 2. |
| "No base CV was found" | A path in `base_cvs` is wrong, or the file is not a `.docx`. |
| `no dated tabs were found` | The bot has not added a tab yet, or this is a different sheet. |
| `has unexpected columns` | A column was renamed, moved or added. The order must match `DAILY_TASK.template.md`. |
| "... could not be read properly" in the notes | A site you track was down or has changed. See [sites/README.md](../sites/README.md). |
| "Your sheet has not been imported yet" | Do step 3. |
| "File not found" under Tailored CV | The CV was moved or deleted. It must be a PDF inside the repo's `cvs` folder. |
| "Port 8477 is already in use" | It is probably already open: go to http://127.0.0.1:8477/. Otherwise add `--port 8500` to the command. |

Still stuck? Paste the message to Claude Code and ask it to help.

## The screens

| Screen | What it shows |
|---|---|
| **Roles** | Today's roles and earlier ones you have not reviewed. Mark each one Reviewed, Applied or Skipped. |
| **CV check** | Each tailored CV beside its base CV, with the changes marked and the result of `verify_cv.py`. |
| **History** | The last 14 days: whether the run finished, new posts found, roles added, CVs made. |

![CV check, in sample mode](../docs/images/interface-cv-check.png)

## What it does not do

- It never sends an email or applies for a job. It opens adverts and copies text; you do the rest.
- It never changes your sheet or your CVs. The only thing you can change on the page is a role's status, saved in `interface/real/`.
- It does not add sites. To track a job board or careers page, see [sites/README.md](../sites/README.md).
- It answers only on this computer. Phone width is for a narrow window, not for opening it from your phone.
- It does not guess. A number that was never saved shows as "Not recorded".

## Good to know

- Your data is in `interface/real/`. It is private and git-ignored, so back it up yourself if your statuses matter to you.
- A tick means Claude judged that a quoted line of your CV supports the requirement. The script proves that the quote is on your CV,
  not that it is a good reason. Read it yourself.
- To start it without the `.bat` file: `python interface/server.py --real --open`.
- Run the tests with `python interface/tests/test_interface.py`. They use fictional data in a temporary folder.
