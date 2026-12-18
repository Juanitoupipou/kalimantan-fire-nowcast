# kalimantan-fire-risk

Next-day forest-fire risk around active fires in Kalimantan (Borneo), from NASA FIRMS detections and ERA5-Land weather, with LightGBM.
MVP: a web map and a Telegram bot that warn users when their area reaches **High** or **Extreme** risk.

> Student research prototype (BINUS AI course, Group 5). **Not an official warning service**: follow BMKG, BNPB and local authorities.

## What the MVP does
- **Web map** (`docs/index.html`, hosted on GitHub Pages): pick a day, see every 28 × 28 km cell coloured by its risk for the next day,
  click a cell for the probability and the 3 main reasons, use *My location* to get a personal alert.
  Fires observed the next day are drawn on top, so anyone can check the forecast against reality.
- **Telegram bot** (`bot/`): share your location → risk level and advice; `/subscribe` → alerts when your cell is High or Extreme.
- **Demo mode**: the days shown are the **test years 2023–2025** (July–November), never used to train the model.
  A live version would replace them with near-real-time FIRMS data and a weather forecast (see *Next steps*).

## Repository layout
```
kalimantan_fire_eda.ipynb   data, EDA, preprocessing, model, and section 9 = export for the app
data/                       raw data (FIRMS csv, ERA5-Land files) – not committed (.gitignore)
processed/  figures/        notebook outputs – not committed
docs/
  index.html                the web map (GitHub Pages serves this folder)
  data/meta.json            grid, dates, risk levels, test metrics      ← written by section 9
  data/days/YYYY-MM-DD.json risk + reasons + observed fires, one file per day
bot/
  bot.py                    Telegram bot
  risk_lookup.py            reads docs/data (no Telegram code, testable alone)
  requirements.txt
```
`docs/data` currently holds **simulated sample data** (2021) so the map and the bot can be developed before the real export.
The page shows a red "SAMPLE DATA" banner until section 9 of the notebook overwrites it.

## 1. Produce the real data (person 1)
1. Run the notebook from the top (weather already downloaded: keep `DOWNLOAD_WEATHER = False`), then section 9.
2. Section 9 fixes the risk thresholds on 2022, prints the **final test results per year** (run it once), and writes `docs/data/`.
   It also prints the best demo days (many fires, most flagged the day before).
3. Commit `docs/data/` (a few MB).

## 2. Run the web map locally (person 2)
```bash
cd docs
python -m http.server 8000      # then open http://localhost:8000
```
(Opening `index.html` directly from the file explorer does not work: the browser blocks reading `data/*.json` from disk.)

**Publish on GitHub Pages:** push the repo → *Settings → Pages → Build and deployment → Deploy from a branch → `main` / `/docs`* → Save.
The map is then at `https://<user>.github.io/kalimantan-fire-risk/` (HTTPS, so *Use my location* works on phones).
Share a given day with `?date=2023-09-15`.

## 3. Run the Telegram bot (person 3)
1. In Telegram, talk to **@BotFather** → `/newbot` → copy the token. Never commit it.
2. Install and run:
```bash
cd bot
pip install -r requirements.txt
# Windows PowerShell:  $env:TELEGRAM_TOKEN="123:ABC"; python bot.py
# Git Bash / macOS / Linux:
TELEGRAM_TOKEN="123:ABC" python bot.py
```
3. Optional: `ADMIN_IDS=<your Telegram user id>` so only you can trigger `/alerts`.

The bot runs on your laptop during the demo (polling, no server needed).

| Command | What it does |
| --- | --- |
| `/start` | welcome message and a *Share my location* button |
| (send a location) | risk for the next day in that cell, reasons and advice |
| `/risk -2.5 115.0` | same for coordinates |
| `/date 2023-09-15` | change the demo day; `/demo` lists suggested days |
| `/subscribe`, `/unsubscribe` | alerts for the last shared location |
| `/alerts 2023-09-15` | simulates the evening job: alerts every subscriber whose cell is High or Extreme that day |

## 4. Demo script (≈ 3 minutes)
1. Open the map on a suggested day in September 2023 (El Niño): many Extreme/High cells in the southern peatlands.
2. Click an Extreme cell: probability and reasons ("3 burning neighbour cells", "drought index 160/203"…).
3. Show the rings = fires observed the next day, and the *Check against reality* box (share of next-day fires flagged the day before).
4. *Pick on map* on a village in a red cell: the personal alert appears.
5. On a phone: share the location with the bot, `/subscribe`, then `/alerts <same day>` → the alert arrives.
6. Open *About the model*: risk levels and test results, limits.

## How it works
1. **Data**: NASA FIRMS VIIRS 375 m detections + ERA5-Land daily weather (Google Earth Engine), 0.25° grid, 2013–2025.
2. **Features** (25): fire history, burning neighbours, dryness (rain sums, KBDI, humidity, VPD), temperature, wind, season, cell history.
3. **Model**: LightGBM, trained on 2013–2021; risk thresholds fixed on 2022 for target recalls of 30 / 50 / 70 % (Extreme / High / Moderate).
4. **Reasons**: LightGBM feature contributions (`pred_contrib`), top 3 pushing the risk up, turned into plain sentences.

Limits: most alerts are false alarms (fire is rare); clouds hide fires from the satellite; at 28 km / one day the model says *which cells around a fire are at risk*, not the direction the fire will move.

## Next steps (live version)
- Evening job on GitHub Actions: download FIRMS near-real-time (API key) and a weather forecast, compute the same features, predict, write `docs/data`, commit.
- Apply the list of removed cells (coal mines, non-Borneo) to the near-real-time file, which has no `type` column.
- Monitor the gap between forecast weather and ERA5-Land; recalibrate if needed.
- Send the Telegram alerts from the same job.
