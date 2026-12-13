"""
app.py - Streamlit GUI for the AIDA PLC agent (navigation shell).

Start (inside the venv, in the agent folder):
  streamlit run app.py
agent/.streamlit/config.toml binds the server to localhost only (no login exists:
anyone who can reach the page could start runs). Pages live in views/.
"""

import streamlit as st

st.set_page_config(page_title="AIDA PLC agent", page_icon="🏭", layout="wide")

pages = [
    st.Page("views/generate.py", title="Generate", icon="🛠", default=True),
    st.Page("views/simulation.py", title="Simulation & tests", icon="🧪"),
    st.Page("views/code_machine.py", title="Code & machine", icon="📄"),
    st.Page("views/history.py", title="History & audit", icon="📜"),
    st.Page("views/deploy.py", title="Deploy to Pi", icon="🚀"),
    st.Page("views/ai_settings.py", title="AI settings", icon="🤖"),
    st.Page("views/engineering.py", title="Engineering settings", icon="⚙"),
]
st.navigation(pages).run()
