# %% [markdown]
# ## 9. Export for the web app (final test evaluation + risk maps)
# Run **once**, after section 8. It uses the LightGBM model trained on 2013–2021 (`gbm`) and
# 1. fixes the risk-level thresholds on the validation year for target recalls (30 / 50 / 70 % of fires),
# 2. scores the test years 2023–2025 **once** (this is the final evaluation: per year, all fires and new fires),
# 3. writes the files read by the web map and the Telegram bot: `docs/data/meta.json` and one file per day
#    in `docs/data/days/` (dry season July–November, cells at Moderate risk or above, with the top 3 reasons).

# %%
from datetime import datetime, timezone
from sklearn.metrics import average_precision_score, precision_recall_curve

WEB_DIR = Path(os.environ.get("WEB_DIR", "docs/data"))
EXPORT_MONTHS = [7, 8, 9, 10, 11]               # dry season, keeps the files small
TARGET_RECALL = {"extreme": 0.30, "high": 0.50, "moderate": 0.70}
LEVEL_NAMES = {0: "Low", 1: "Moderate", 2: "High", 3: "Extreme"}
(WEB_DIR / "days").mkdir(parents=True, exist_ok=True)
for old in (WEB_DIR / "days").glob("*.json"):   # remove files of a previous export (or the sample data)
    old.unlink()

# ---- 1. thresholds on the validation year (never on the test years) ----
def threshold_for_recall(y, p, target):
    prec, rec, thr = precision_recall_curve(y, p)
    ok = rec[:-1] >= target
    k = int(np.argmax(np.where(ok, prec[:-1], -1)))
    return float(thr[k]), float(prec[k]), float(rec[k])

levels = {}
for name, target in TARGET_RECALL.items():
    t, pr, rc = threshold_for_recall(val.y.values, p_val, target)
    levels[name] = dict(threshold=round(t, 5), target_recall=target, precision_val=round(pr, 3), recall_val=round(rc, 3))
TH = (levels["moderate"]["threshold"], levels["high"]["threshold"], levels["extreme"]["threshold"])
assert TH[0] < TH[1] < TH[2], TH
print("thresholds fixed on validation:", json.dumps(levels, indent=1))

# ---- 2. final evaluation on the test years (run once) ----
p_test = gbm.predict_proba(test[FEATURES])[:, 1]
T = test.copy()
T["p"] = p_test
T["level"] = np.select([T.p >= TH[2], T.p >= TH[1], T.p >= TH[0]], [3, 2, 1], 0)

def scores(part):
    y, p, lv = part.y.values, part.p.values, part.level.values
    if y.sum() == 0:
        return dict(rows=int(len(y)), fires=0)
    out = dict(rows=int(len(y)), fires=int(y.sum()), fire_rate=round(float(y.mean()), 4),
               pr_auc=round(float(average_precision_score(y, p)), 3),
               pr_auc_persistence=round(float(average_precision_score(y, part.fire_today.values)), 3))
    for lv_min, name in [(1, "moderate_or_above"), (2, "high_or_above"), (3, "extreme")]:
        flag = lv >= lv_min
        out[f"recall_{name}"] = round(float(y[flag].sum() / y.sum()), 3)
        out[f"precision_{name}"] = round(float(y[flag].mean()), 3) if flag.any() else None
    return out

test_metrics = {}
for yr, part in T.groupby(T.date.dt.year):
    test_metrics[str(yr)] = dict(all_fires=scores(part), new_fires=scores(part[part.fire_today == 0]))
test_metrics["all"] = dict(all_fires=scores(T), new_fires=scores(T[T.fire_today == 0]))
print("\nFINAL TEST RESULTS:")
print(pd.DataFrame({k: v["all_fires"] for k, v in test_metrics.items()}).T.to_string())
print("\nnew fires only:")
print(pd.DataFrame({k: v["new_fires"] for k, v in test_metrics.items()}).T.to_string())
SUMMARY["test_final"] = test_metrics
SUMMARY["risk_levels"] = levels

# ---- 3. reasons: top 3 features pushing the risk up (LightGBM contributions) ----
def reason(feature, v):
    # returns None when the value would not explain anything to a user (e.g. "0 MW", "wind pattern")
    if feature in ("log_frp_sum", "log_nb_frp_sum", "fire_count", "nb_fire_cells", "fire_days_7d",
                   "fire_days_30d", "upwind_fire", "upwind_fire_ws") and v <= 0:
        return None
    if feature == "fire_days_7d":   return f"fire on {v:.0f} of the last 7 days"
    if feature == "fire_days_30d":  return f"fire on {v:.0f} of the last 30 days"
    if feature == "days_since_fire":
        return "burning today" if v == 0 else ("no fire in the past year" if v >= 365 else f"last fire {v:.0f} days ago")
    if feature == "fire_today":     return "burning today" if v > 0 else "not burning today"
    if feature == "fire_count":     return f"{v:.0f} fire detections today"
    if feature == "log_frp_sum":    return f"fire power today {np.expm1(v):.0f} MW"
    if feature == "nb_fire_cells":  return f"{v:.0f} burning neighbour cell{'s' if v != 1 else ''}"
    if feature == "log_nb_frp_sum": return f"fire power in neighbouring cells {np.expm1(v):.0f} MW"
    if feature in ("upwind_fire", "upwind_fire_ws"): return "fire in a neighbouring cell"
    if feature == "precip":         return f"{v:.1f} mm of rain today"
    if feature == "precip_7d":      return f"{v:.0f} mm of rain in 7 days"
    if feature == "precip_30d":     return f"only {v:.0f} mm of rain in 30 days" if v < 150 else f"{v:.0f} mm of rain in 30 days"
    if feature == "precip_90d":     return f"{v:.0f} mm of rain in 90 days"
    if feature == "dry_days":       return f"{v:.0f} dry days in a row"
    if feature == "kbdi":           return f"drought index {v:.0f}/203"
    if feature == "rh_mean":        return f"humidity {v:.0f} %"
    if feature == "vpd_max":        return f"dry air (VPD {v:.1f} kPa)"
    if feature == "t2m_max":        return f"hot day ({v:.0f} °C)"
    if feature == "wind_speed":     return f"wind {v:.1f} m/s"
    if feature in ("wind_u", "wind_v"): return None
    if feature in ("doy_sin", "doy_cos"): return "peak of the dry season"
    if feature == "cell_fire_rate": return f"burns often in past years ({v * 100:.0f} % of days)"
    return f"{feature} = {v:.2f}"

E = T[T.date.dt.month.isin(EXPORT_MONTHS)]
flagged = E[E.level > 0].copy()
contrib = gbm.booster_.predict(flagged[FEATURES], pred_contrib=True)[:, :-1]   # last column = bias
top = np.argsort(-contrib, axis=1)[:, :8]
X = flagged[FEATURES].values
reasons = []
for r in range(len(flagged)):
    out = []
    for k in top[r]:
        if contrib[r, k] <= 0:
            break
        txt = reason(FEATURES[k], X[r, k])
        if txt and txt not in out:
            out.append(txt)
        if len(out) == 3:
            break
    reasons.append(out)
flagged["reasons"] = reasons

# ---- 4. write the files ----
cells = [[int(c), float(la), float(lo)] for c, la, lo in
         T[["cell", "lat", "lon"]].drop_duplicates("cell").sort_values("cell").itertuples(index=False)]
dates = sorted(E.date.dt.strftime("%Y-%m-%d").unique())
day_stats = {}
by_day_flag = {d: g for d, g in flagged.groupby(flagged.date.dt.strftime("%Y-%m-%d"))}
for d, g in E.groupby(E.date.dt.strftime("%Y-%m-%d")):
    fl = by_day_flag.get(d, flagged.iloc[0:0])
    fires_next = g.loc[g.y == 1, "cell"].astype(int).tolist()
    caught = int(fl.y.sum())
    risk = [[int(c), round(float(p), 3), int(lv), rs] for c, p, lv, rs in
            fl.sort_values("p", ascending=False)[["cell", "p", "level", "reasons"]].itertuples(index=False)]
    day = dict(date=d, risk=risk,
               fires_today=g.loc[g.fire_today == 1, "cell"].astype(int).tolist(),
               fires_next_day=fires_next)
    with open(WEB_DIR / "days" / f"{d}.json", "w") as f:
        json.dump(day, f, separators=(",", ":"))
    day_stats[d] = dict(extreme=int((fl.level == 3).sum()), high=int((fl.level == 2).sum()),
                        moderate=int((fl.level == 1).sum()), fires_next=len(fires_next), caught=caught)

# demo days: many next-day fires, a high share of them flagged the day before
ds = pd.DataFrame(day_stats).T
ds["recall"] = ds.caught / ds.fires_next.replace(0, np.nan)
demo = ds[ds.fires_next >= ds.fires_next.quantile(0.9)].sort_values("recall", ascending=False).head(5)
meta = dict(
    generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    model="LightGBM trained on 2013-2021; thresholds fixed on 2022; shown days are test years (never used for training)",
    grid_step=RES, cells=cells, dates=dates, levels=levels, day_stats=day_stats,
    demo_dates=demo.index.tolist(), test_metrics=test_metrics,
    disclaimer=("Student research prototype (BINUS AI course, Group 5). Not an official warning service: "
                "follow BMKG, BNPB and local authorities."),
)
with open(WEB_DIR / "meta.json", "w") as f:
    json.dump(meta, f, separators=(",", ":"))
size_mb = sum(p.stat().st_size for p in WEB_DIR.rglob("*.json")) / 1e6
print(f"\nwrote {len(dates)} day files + meta.json to {WEB_DIR} ({size_mb:.1f} MB)")
print("suggested demo days (date, fires next day, share flagged the day before):")
print(demo[["fires_next", "caught", "recall"]].round(2).to_string())
json.dump(SUMMARY, open(OUT_DIR / "eda_summary.json", "w"), indent=1, default=str)
