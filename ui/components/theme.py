"""Light / dark theme toggle. Syncs Streamlit's cached theme selection and reloads."""

from __future__ import annotations

import streamlit as st

THEME_KEY = "ui_theme"  # Light | Dark | System
_APPLIED_KEY = "_theme_applied"
_OPTIONS = ("Light", "Dark", "System")


def _context_type() -> str:
    raw = getattr(st.context.theme, "type", None) or "light"
    return "Dark" if str(raw).lower() == "dark" else "Light"


def current_mode() -> str:
    """Effective light/dark for CSS (System resolves via st.context.theme)."""
    pref = st.session_state.get(THEME_KEY, "System")
    if pref in ("Light", "Dark"):
        return pref
    return _context_type()


def _push_native_theme(selection: str) -> None:
    """Persist Streamlit's theme cache and reload so the native theme applies."""
    st.html(
        f"""
<script>
(function () {{
  const win = window.parent;
  if (!win || win === window) return;
  const selection = {selection!r};
  const key = "stActiveTheme-" + win.location.pathname + "-v2";
  try {{
    win.localStorage.setItem(key, JSON.stringify(selection));
  }} catch (e) {{}}
  const flag = "araThemeReload:" + selection;
  if (win.sessionStorage.getItem(flag) === "1") {{
    win.sessionStorage.removeItem(flag);
    return;
  }}
  win.sessionStorage.setItem(flag, "1");
  win.location.reload();
}})();
</script>
""",
        unsafe_allow_javascript=True,
    )


def render_toggle() -> str:
    """Sidebar control. Returns the effective mode: Light or Dark."""
    st.caption("Appearance")
    choice = st.segmented_control(
        "Theme",
        options=list(_OPTIONS),
        default="System",
        key=THEME_KEY,
        label_visibility="collapsed",
        width="stretch",
        help="Light, dark, or match your system setting.",
    )
    if choice is None:
        choice = "System"
        st.session_state[THEME_KEY] = choice

    applied = st.session_state.get(_APPLIED_KEY)
    if applied is None:
        # First paint in this session — remember preference, don't force a reload.
        st.session_state[_APPLIED_KEY] = choice
    elif choice != applied:
        st.session_state[_APPLIED_KEY] = choice
        _push_native_theme(choice)

    return current_mode()
