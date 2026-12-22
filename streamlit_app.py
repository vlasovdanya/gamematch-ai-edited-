from __future__ import annotations

import hashlib
import html
import os
import uuid

import streamlit as st

API_URL = os.getenv("API_URL", "").rstrip("/")

st.set_page_config(page_title="GameMatch AI", page_icon="🎮", layout="wide")

EXAMPLES = [
    "Страшный хоррор на вечер с друзьями",
    "Уютная игра про ферму, чтобы расслабиться",
    "Как Hollow Knight, но короче",
    "Космическая стратегия с торговлей",
    "Детектив с расследованием убийства",
    "Roguelike with deck building",
]

ICONS = [
    ("horror", "👻"), ("хоррор", "👻"), ("zombie", "🧟"), ("roguelike", "🎲"), ("рогалик", "🎲"), ("metroidvania", "🗺️"),
    ("souls", "⚔️"), ("fps", "🔫"), ("shooter", "🔫"), ("шутер", "🔫"), ("racing", "🏎️"), ("гонки", "🏎️"),
    ("farming", "🌾"), ("ферма", "🌾"), ("city builder", "🏙️"), ("strategy", "♟️"), ("стратег", "♟️"),
    ("puzzle", "🧩"), ("головолом", "🧩"), ("platformer", "🏃"), ("платформер", "🏃"), ("space", "🚀"), ("космос", "🚀"),
    ("sports", "⚽"), ("спорт", "⚽"), ("survival", "🏕️"), ("выжива", "🏕️"), ("rpg", "🛡️"), ("ролев", "🛡️"),
    ("detective", "🕵️"), ("детектив", "🕵️"), ("simulation", "🛠️"), ("симулятор", "🛠️"), ("adventure", "🧭"), ("action", "💥"),
]
PRICE_BADGE = {"free": ("Бесплатно", "#2e7d32"), "low": ("Недорого", "#1565c0"), "mid": ("Средняя цена", "#ef6c00"), "high": ("Дорогая", "#c62828")}
DIFF_BADGE = {"easy": "Лёгкая", "medium": "Средняя", "hard": "Сложная"}

CSS = """
<style>
.gm-card{display:flex;gap:16px;padding:14px;margin:10px 0;border:1px solid rgba(128,128,128,.28);border-radius:14px;
  background:rgba(128,128,128,.06);align-items:stretch}
.gm-cover{flex:0 0 230px;min-height:108px;border-radius:10px;display:flex;align-items:center;justify-content:center;
  font-size:44px;background-size:cover;background-position:center;position:relative;overflow:hidden}
.gm-cover .gm-rank{position:absolute;top:6px;left:6px;background:rgba(0,0,0,.65);color:#fff;font-size:13px;font-weight:700;
  border-radius:8px;padding:2px 8px}
.gm-body{flex:1;min-width:0}
.gm-title{font-size:19px;font-weight:700;line-height:1.25;margin:0 0 4px}
.gm-title small{font-weight:400;opacity:.6;font-size:14px}
.gm-meta{font-size:13px;opacity:.75;margin-bottom:6px}
.gm-chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
.gm-chip{font-size:12px;padding:2px 9px;border-radius:999px;border:1px solid rgba(128,128,128,.35);white-space:nowrap}
.gm-chip.g{background:rgba(99,102,241,.14);border-color:rgba(99,102,241,.4)}
.gm-badge{font-size:12px;font-weight:600;padding:2px 9px;border-radius:999px;color:#fff;white-space:nowrap}
.gm-why{font-size:14px;margin-top:8px}
.gm-link{display:inline-block;margin-top:8px;font-size:13px;font-weight:600;text-decoration:none}
@media (max-width:700px){.gm-card{flex-direction:column}.gm-cover{flex-basis:auto;min-height:140px}}
</style>
"""


def _local():
    from gamematch.service import get_agent

    return get_agent()


def ask(message: str) -> dict:
    sid = st.session_state.sid
    if API_URL:
        import requests

        r = requests.post(f"{API_URL}/chat", json={"session_id": sid, "message": message}, timeout=60)
        r.raise_for_status()
        return r.json()
    return _local().chat(sid, message).to_dict()


def send_feedback(rating: int, comment: str) -> None:
    sid = st.session_state.sid
    if API_URL:
        import requests

        requests.post(f"{API_URL}/feedback", json={"session_id": sid, "rating": rating, "comment": comment}, timeout=10)
    else:
        from gamematch.service import save_feedback

        save_feedback(sid, rating, comment)


def reset() -> None:
    st.session_state.sid = uuid.uuid4().hex
    st.session_state.messages = []


def _icon(g: dict) -> str:
    feats = " ".join([*g.get("genres", []), *g.get("tags", [])]).lower()
    return next((emoji for key, emoji in ICONS if key in feats), "🎮")


def _gradient(title: str) -> str:
    h = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:6], 16)
    a, b = h % 360, (h // 360) % 360
    return f"linear-gradient(135deg,hsl({a},55%,32%),hsl({b},60%,22%))"


def _cover_url(g: dict) -> str:
    if g.get("cover_url"):
        return g["cover_url"]
    if g.get("steam_appid"):
        return f"https://cdn.cloudflare.steamstatic.com/steam/apps/{g['steam_appid']}/header.jpg"
    return ""


def game_card(g: dict, rank: int) -> str:
    e = html.escape
    url = _cover_url(g)

    bg = f"url('{e(url, quote=True)}'),{_gradient(g['title'])}" if url else _gradient(g["title"])
    price_label, price_color = PRICE_BADGE.get(g.get("price_tier", "mid"), PRICE_BADGE["mid"])
    chips = "".join(f'<span class="gm-chip g">{e(x)}</span>' for x in g.get("genres", [])[:3])
    chips += "".join(f'<span class="gm-chip">{e(x)}</span>' for x in g.get("tags", [])[:5])
    badges = (
        f'<span class="gm-badge" style="background:{price_color}">{price_label}</span> '
        f'<span class="gm-badge" style="background:#6a1b9a">★ {g["rating"]:g}/100</span> '
        + ('<span class="gm-badge" style="background:#00838f">👥 кооператив</span> ' if g.get("coop") else "")
    )
    year = f" <small>({e(str(g['year']))})</small>" if g.get("year") else ""
    link = (f'<a class="gm-link" href="{e(g["store_url"], quote=True)}" target="_blank" rel="noopener">Открыть в Steam ↗</a>'
            if g.get("store_url") else "")
    return (
        f'<div class="gm-card"><div class="gm-cover" style="background-image:{bg}">{_icon(g)}'
        f'<span class="gm-rank">#{rank}</span></div><div class="gm-body">'
        f'<div class="gm-title">{e(g["title"])}{year}</div>'
        f'<div class="gm-meta">{e(", ".join(g.get("platforms", [])))} · ~{g["hours"]:g} ч · сложность: '
        f'{DIFF_BADGE.get(g.get("difficulty", "medium"), "")}</div>'
        f'<div>{badges}</div><div class="gm-chips">{chips}</div>'
        f'<div class="gm-why"><b>Почему подходит:</b> {e(g.get("why", ""))}</div>{link}</div></div>'
    )


def render_results(results: list[dict]) -> None:
    for i, g in enumerate(results, 1):
        st.markdown(game_card(g, i), unsafe_allow_html=True)
        if g.get("description"):
            with st.expander(f"Описание: {g['title']}"):
                st.write(g["description"])


def handle(prompt: str) -> None:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Ищу подходящие игры…"):
            try:
                data = ask(prompt)
            except Exception as exc:
                data = {"reply": f"Не получилось получить ответ: {exc}", "results": []}
        _show_assistant(data)
    st.session_state.messages.append({"role": "assistant", "content": data["reply"], "results": data.get("results", [])})


def _show_assistant(data: dict) -> None:
    results = data.get("results", [])
    if results:

        lines = data["reply"].split("\n")
        notes = [ln for ln in lines if ln.startswith(("Учёл", "Игр, подходящих", "Можно уточнить"))]
        st.markdown("**Вот что я подобрал:**")
        render_results(results)
        if notes:
            st.caption(" ".join(notes))
    else:
        st.markdown(data["reply"])


if "sid" not in st.session_state:
    reset()
st.markdown(CSS, unsafe_allow_html=True)

st.title("🎮 GameMatch AI")
st.caption("Опишите игру своими словами — жанр, настроение, с кем играете, на что похоже. Можно по-русски и по-английски.")

with st.sidebar:
    st.button("Новый диалог", on_click=reset, use_container_width=True)
    try:
        if not API_URL:
            st.caption(f"В базе игр: {len(_local().catalog.games):,}".replace(",", " "))
    except Exception:
        pass
    st.markdown("### Оцените подборку")
    rating = st.radio("Оценка", [5, 4, 3, 2, 1], horizontal=True, label_visibility="collapsed")
    comment = st.text_input("Комментарий (необязательно)")
    if st.button("Отправить оценку", use_container_width=True):
        send_feedback(rating, comment)
        st.success("Спасибо!")

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        if m["role"] == "assistant":
            _show_assistant(m)
        else:
            st.markdown(m["content"])

queued = st.session_state.pop("queued", None)
if not st.session_state.messages:
    st.markdown("**Попробуйте, например:**")
    cols = st.columns(3)
    for i, ex in enumerate(EXAMPLES):
        if cols[i % 3].button(ex, key=f"ex{i}", use_container_width=True):
            st.session_state.queued = ex
            st.rerun()
elif st.session_state.messages[-1].get("results"):
    cols = st.columns(4)
    for col, (label, text) in zip(cols, [("➕ Ещё варианты", "ещё варианты"), ("💸 Подешевле", "подешевле"),
                                         ("🔥 Посложнее", "посложнее"), ("😌 Попроще", "попроще")]):
        if col.button(label, key=f"q_{label}_{len(st.session_state.messages)}", use_container_width=True):
            st.session_state.queued = text
            st.rerun()

prompt = st.chat_input("Какую игру ищете?") or queued
if prompt:
    handle(prompt)
