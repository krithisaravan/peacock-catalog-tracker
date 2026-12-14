"""Peacock catalog tracker dashboard.

    streamlit run dashboard/app.py

Reads only the dbt marts tables, using a read-only database login
(see setup/dashboard_reader.sql). Credentials come from Streamlit secrets
([postgres] section) when deployed, or the usual PG* environment variables
when run locally.
"""
from __future__ import annotations

import datetime as dt

import altair as alt
import pandas as pd
import psycopg
import streamlit as st

st.set_page_config(page_title="Peacock Catalog Tracker", layout="wide")

# ---- palette (categorical slots 1-3, validated light mode; see README) ----
SERVICES = {"peacock": "Peacock", "max": "HBO Max", "paramount_plus": "Paramount+"}
COLORS = {"Peacock": "#257de0", "HBO Max": "#f47230", "Paramount+": "#00b894"}
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e9e9e9"
ORDER = list(COLORS)


# ---- data -----------------------------------------------------------------
def conninfo() -> dict:
    try:
        if "postgres" in st.secrets:
            return dict(st.secrets["postgres"])
    except Exception:  # no secrets file: fall back to PG* env vars
        pass
    return {}


@st.cache_data(ttl=3600, show_spinner=False)
def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    with psycopg.connect(**conninfo()) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c.name for c in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    if "provider_group" in df:
        df["service"] = df["provider_group"].map(SERVICES)
    return df


def media_clause(media: str) -> tuple[str, tuple]:
    return ("", ()) if media == "all" else (" and media_type = %s", (media,))


def axis_style(chart: alt.Chart) -> alt.Chart:
    return (chart.configure_view(stroke=None)
            .configure_axis(gridColor=GRID, domain=False, tickColor=GRID, labelColor=TEXT_2,
                            titleColor=TEXT_2, labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
            .configure_legend(labelColor=TEXT, title=None, orient="top", labelFontSize=12, symbolStrokeWidth=3)
            .configure(background="transparent"))


# ---- header ---------------------------------------------------------------
daily_all = query("select snapshot_date, provider_group, media_type, content_origin, titles from marts.mart_daily_catalog")
if daily_all.empty:
    st.warning("No data yet. The first snapshot hasn't been modeled.")
    st.stop()
first_day, last_day = daily_all["snapshot_date"].min(), daily_all["snapshot_date"].max()

st.title("What's streaming on Peacock, and what's leaving")
st.caption(f"Daily snapshots of Peacock, HBO Max and Paramount+ (US, subscription) since "
           f"{first_day:%b %-d, %Y}. Last updated {last_day:%b %-d, %Y}.")

media_label = st.segmented_control("Show", ["All titles", "Movies", "TV"], default="All titles")
media = {"All titles": "all", "Movies": "movie", "TV": "tv"}[media_label or "All titles"]
daily = daily_all if media == "all" else daily_all[daily_all["media_type"] == media]

mc, mp = media_clause(media)
events = query("select event_date, provider_group, media_type, event_type, title_key from marts.fct_catalog_events "
               "where event_date >= %s" + mc, (last_day - dt.timedelta(days=13), *mp))
week = events[events["event_date"] > last_day - dt.timedelta(days=7)]

# ---- summary tiles ----------------------------------------------------------
today = daily[daily["snapshot_date"] == last_day]
cols = st.columns(len(ORDER))
for col, name in zip(cols, ORDER):
    t = today[today["service"] == name]
    total = int(t["titles"].sum())
    nbcu = int(t.loc[t["content_origin"] == "nbcu", "titles"].sum())
    w = week[week["service"] == name]
    added, removed = int((w["event_type"] == "added").sum()), int((w["event_type"] == "removed").sum())
    with col:
        st.markdown(f"<span style='display:inline-block;width:10px;height:10px;border-radius:2px;"
                    f"background:{COLORS[name]};margin-right:6px'></span>**{name}**", unsafe_allow_html=True)
        st.metric(name, f"{total:,} titles", f"{added - removed:+,} this week", delta_color="off",
                  label_visibility="collapsed")
        st.caption(f"{nbcu / total:.0%} NBCU-owned · {added} added, {removed} removed in the last 7 days"
                   if total else "No titles")

# ---- catalog change over time ---------------------------------------------------
st.subheader("Catalog size, change since tracking began")
size = daily.groupby(["snapshot_date", "service"], as_index=False)["titles"].sum()
base = size[size["snapshot_date"] == first_day].set_index("service")["titles"]
size["change"] = size["titles"] / size["service"].map(base) - 1
size["date"] = pd.to_datetime(size["snapshot_date"])

SCALE = alt.Scale(domain=ORDER, range=[COLORS[s] for s in ORDER])
color = alt.Color("service:N", scale=SCALE, legend=alt.Legend(title=None, orient="top", direction="horizontal"))
nearest = alt.selection_point(nearest=True, on="pointerover", fields=["date"], empty=False)
x = alt.X("date:T", title=None, axis=alt.Axis(format="%b %-d", grid=False, tickCount="day"))
y = alt.Y("change:Q", title="Change in titles", axis=alt.Axis(format="+.1%", tickCount=5))
lines = alt.Chart(size).mark_line(strokeWidth=2, strokeCap="round", strokeJoin="round").encode(x=x, y=y, color=color)
last = alt.Chart(size[size["snapshot_date"] == last_day]).mark_circle(size=64, opacity=1).encode(x=x, y=y, color=color)
hover = alt.Chart(size).mark_rule(color=TEXT_2, strokeWidth=1).encode(
    x="date:T", opacity=alt.condition(nearest, alt.value(0.6), alt.value(0)),
    tooltip=[alt.Tooltip("date:T", title="Date", format="%b %-d"), alt.Tooltip("service:N", title="Service"),
             alt.Tooltip("titles:Q", title="Titles", format=","), alt.Tooltip("change:Q", title="Change", format="+.1%")],
).add_params(nearest)
dots = alt.Chart(size).mark_circle(size=64, stroke="white", strokeWidth=2).encode(
    x=x, y=y, color=color, opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
    tooltip=[alt.Tooltip("date:T", title="Date", format="%b %-d"), alt.Tooltip("service:N", title="Service"),
             alt.Tooltip("titles:Q", title="Titles", format=","), alt.Tooltip("change:Q", title="Change", format="+.1%")])
zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=TEXT_2, strokeWidth=1).encode(y="y:Q")
st.altair_chart(axis_style((zero + lines + last + hover + dots).properties(height=320)),
                width="stretch", theme=None)
with st.expander("Show data"):
    st.dataframe(size.pivot(index="snapshot_date", columns="service", values="titles")[ORDER],
                 width="stretch")

# ---- ownership ------------------------------------------------------------------
left, right = st.columns([1, 1], gap="large")
with left:
    st.subheader("Share of catalog that's NBCU-owned")
    own = today.groupby("service").apply(
        lambda g: g.loc[g["content_origin"] == "nbcu", "titles"].sum() / g["titles"].sum(), include_groups=False
    ).rename("share").reset_index()
    bar_y = alt.Y("service:N", sort=ORDER, title=None, axis=alt.Axis(labelFontSize=13, labelColor=TEXT, ticks=False))
    bars = alt.Chart(own).mark_bar(size=22, cornerRadiusEnd=4).encode(
        x=alt.X("share:Q", title=None, axis=alt.Axis(format="%", tickCount=4), scale=alt.Scale(domain=[0, 1])),
        y=bar_y, color=alt.Color("service:N", scale=SCALE, legend=None),
        tooltip=[alt.Tooltip("service:N", title="Service"), alt.Tooltip("share:Q", title="NBCU-owned", format=".0%")])
    labels = alt.Chart(own).mark_text(align="left", dx=6, color=TEXT, fontSize=13).encode(
        x="share:Q", y=bar_y, text=alt.Text("share:Q", format=".0%"))
    st.altair_chart(axis_style((bars + labels).properties(height=150)), width="stretch", theme=None)
    st.caption("Owned = produced by a Universal/NBCU company or an NBCU network, per TMDB credits. "
               "A proxy: co-productions and licensing deals can be misclassified.")

with right:
    st.subheader("Titles that switched services")
    moves = query("select title, from_service, to_service, left_on, arrived_on from marts.mart_title_moves "
                  "where 1=1" + mc + " order by greatest(left_on, arrived_on) desc limit 50", mp)
    if moves.empty:
        st.info("No titles have moved between the tracked services yet.")
    else:
        moves["From"] = moves["from_service"].map(SERVICES)
        moves["To"] = moves["to_service"].map(SERVICES)
        st.dataframe(moves.rename(columns={"title": "Title", "left_on": "Left old service", "arrived_on": "Arrived on new service"})
                     [["Title", "From", "To", "Arrived on new service", "Left old service"]], hide_index=True, width="stretch")
        st.caption("Titles often arrive on the new service before leaving the old one, "
                   "so they stream on both for a while.")

# ---- recent changes ---------------------------------------------------------------
st.subheader("Recent changes")
recent = query("select e.event_date, e.provider_group, e.event_type, t.title, t.media_type, t.content_origin, t.release_year "
               "from marts.fct_catalog_events e join marts.dim_title t using (title_key) "
               "where e.event_date >= %s" + mc.replace("media_type", "e.media_type") + " order by e.event_date desc, t.title",
               (last_day - dt.timedelta(days=13), *mp))
f1, f2 = st.columns([2, 1])
pick = f1.multiselect("Services", ORDER, default=["Peacock"])
kind = f2.segmented_control("Change", ["Both", "Added", "Removed"], default="Both")
r = recent[recent["service"].isin(pick)]
if kind and kind != "Both":
    r = r[r["event_type"] == kind.lower()]
st.dataframe(
    r.assign(event_type=r["event_type"].str.capitalize(),
             media_type=r["media_type"].map({"movie": "Movie", "tv": "TV"}),
             content_origin=r["content_origin"].map({"nbcu": "NBCU", "licensed": "Licensed", "unknown": "?"}))
     .rename(columns={"event_date": "Date", "service": "Service", "event_type": "Change", "title": "Title",
                      "media_type": "Type", "content_origin": "Owner", "release_year": "Year"})
     [["Date", "Service", "Change", "Title", "Type", "Year", "Owner"]],
    hide_index=True, width="stretch", height=320,
    column_config={"Year": st.column_config.NumberColumn(format="%d")})
st.caption("Last 14 days. A title counts as removed after missing two daily snapshots in a row; "
           "shorter gaps are treated as data noise.")

# ---- monthly churn ------------------------------------------------------------------
st.subheader("Monthly churn")
churn = query("select provider_group, month_start, sum(removals)::float / nullif(sum(titles_at_start), 0) as churn "
              "from marts.mart_monthly_churn where 1=1" + mc + " group by 1, 2 order by 2", mp)
# Only full calendar months: the month tracking started in is partial.
first_full_month = (first_day.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
full = churn[pd.to_datetime(churn["month_start"]).dt.date >= first_full_month] if not churn.empty else churn
if full["month_start"].nunique() < 2:
    st.info("Monthly churn (share of each catalog removed per month) appears once two full calendar months "
            "have been tracked.")
else:
    st.altair_chart(axis_style(alt.Chart(full).mark_bar(cornerRadiusEnd=4).encode(
        x=alt.X("month_start:T", title=None, axis=alt.Axis(format="%b %Y")),
        xOffset=alt.XOffset("service:N", sort=ORDER), y=alt.Y("churn:Q", title="Removed", axis=alt.Axis(format="%")),
        color=color, tooltip=["service", alt.Tooltip("churn:Q", format=".1%")]).properties(height=260)),
        width="stretch", theme=None)

# ---- about ----------------------------------------------------------------------------
st.divider()
with st.expander("How this works"):
    st.markdown(
        "- Every morning a GitHub Actions job pulls each service's US subscription catalog from TMDB and stores a snapshot.\n"
        "- dbt turns the snapshots into a history of when each title was available (a Type 2 slowly changing dimension).\n"
        "- Days the job didn't run count as *unknown*, not as removals. Pulls that come back far smaller than the day "
        "before are flagged and ignored.\n"
        "- Code: [github.com/krithisaravan/peacock-catalog-tracker](https://github.com/krithisaravan/peacock-catalog-tracker)")
st.caption("Independent project using public data; not affiliated with or endorsed by NBCUniversal, Warner Bros. "
           "Discovery or Paramount. Data from [TMDB](https://www.themoviedb.org); streaming availability provided by "
           "[JustWatch](https://www.justwatch.com). This product uses the TMDB API but is not endorsed or certified by TMDB.")
