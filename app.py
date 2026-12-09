"""
Sector Rotation – Results Basis

Files
  app.py              entry point: loads data, draws the filter bar, top navigation
  data.py             Google Sheets loading, cleaning, Sector › Industry › Group › Sub group mapping
  ui.py               design (CSS) and reusable pieces: filter bar, stat strip, expandable table
  dashboard.py        main page: expandable Sector › Industry Group › Company table
  all_data.py         every company and column, sortable, CSV download
  calculator.py       one formula box for maths on several columns, as a line graph over quarters

Run:  streamlit run app.py
"""

import streamlit as st

import ui
from data import DataError, get_calc_data, get_data

try:                                    # page files next to app.py …
    import all_data
    import calculator
    import dashboard
except ModuleNotFoundError:             # … or inside a "views" folder — both work
    from views import all_data, calculator, dashboard

st.set_page_config(page_title="Sector Rotation", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")
ui.inject_css()

try:
    df, numeric = get_data()
except DataError as e:
    st.error(str(e))
    st.info("Share both sheets as **Anyone with the link → Viewer**, then press ↻.")
    st.stop()

nav = st.navigation(
    [
        st.Page(dashboard.render, title="Dashboard", icon="📈", url_path="dashboard", default=True),
        st.Page(all_data.render, title="All data", icon="🗂️", url_path="all-data"),
        st.Page(calculator.render, title="Calculator", icon="🧮", url_path="calculator"),
    ],
    position="top",
)

TITLES = {
    "Dashboard": ("Results basis", "Sector Rotation",
                  "Open a sector to see its industry groups, then the companies inside."),
    "All data": ("Results basis", "All companies",
                 "Every company and every column from the results sheet."),
    "Calculator": ("Results basis", "Calculator",
                   "Do maths on several columns and see the result for every quarter as a line graph."),
}
ui.page_title(*TITLES.get(nav.title, TITLES["Dashboard"]))

# filters are drawn here (not inside a page) so they stay set when you switch pages
if nav.title == "Calculator":           # the calculator reads its own sheet (REVENUE / GP per quarter)
    try:
        df, numeric = get_calc_data()
    except DataError as e:
        st.error(str(e))
        st.stop()
view = ui.filter_bar(df)
st.session_state["ctx"] = {"df": df, "view": view, "numeric": numeric}
nav.run()