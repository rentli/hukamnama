# Daily Hukamnama display

Every day this fetches the Hukamnama from BaniDB, checks it against SGPC's record
for the same date, draws it for the e-paper screens and publishes it as a web page.

## Set it up (about 10 minutes, easiest on a computer)

1. Make a free account at github.com. Create a new **public** repository called `hukamnama`.
2. Unzip this folder. In the repository choose **Add file > Upload files** and drag in
   `hukamnama.py`, `requirements.txt`, `README.md` and the whole `fonts` folder. Press **Commit changes**.
3. Go to **Settings > Pages**. Under **Source**, choose **GitHub Actions**.
4. Choose **Add file > Create new file**. For the name, type exactly
   `.github/workflows/daily.yml`
   Open `daily.yml` from this folder in a text editor, copy all of it, paste it in, and commit.
5. Open the **Actions** tab, choose **Daily Hukamnama**, then **Run workflow**.
6. After a minute or two, open `https://YOUR-USERNAME.github.io/hukamnama/` on your phone.

It then runs by itself several times each morning. Later tries do nothing if the day is already done.

## What it shows

- The Rahao lines. If the Shabad has no Rahao, the opening lines.
- Gurmukhi exactly as BaniDB gives it. English is BaniDB's published translation,
  with only the verse numbers and "Pause" marker removed.

## When something is wrong

- **Not published yet:** the previous day stays, with its own date.
- **BaniDB and SGPC disagree:** the new one is held back and the page says so.
- **SGPC can't be reached:** it waits until 5am UTC, then shows BaniDB's text marked "Not yet checked".
- **A red cross in the Actions tab:** open it, and read the "Fetch, check and draw" step.

SGPC's record is an undocumented part of its website, so that check could stop working one day.

The repository and page are public. They hold only the Hukamnama, nothing about you.
