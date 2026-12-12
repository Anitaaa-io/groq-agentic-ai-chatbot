
import json
import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime

from chatbot import generate_streaming_response
from ani_auth import render_auth_gate, sign_out
from supabase_chat import (
    create_conversation,
    list_conversations,
    load_messages,
    save_message,
    clear_conversation,
    delete_all_history,
    rename_conversation,
)


# ==========================================================
# PAGE CONFIG
# ==========================================================

st.set_page_config(
    page_title="ANI ✦",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Authentication gate: no chat data is loaded before login.
auth = render_auth_gate()

if auth is None:
    st.stop()

supabase, user_id = auth


# ==========================================================
# SESSION STATE
# ==========================================================

DEFAULTS = {
    "conversation_id": None,
    "messages": [],
    "pending_generation": False,
    "temperature": 0.7,
    "max_tokens": 1500,
    "editing_index": None,
    "tool_events": [],
    "last_error": None,
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ==========================================================
# CHAT HELPERS
# ==========================================================

def create_new_chat():
    cid = create_conversation(supabase, user_id)

    st.session_state.conversation_id = cid
    st.session_state.messages = []
    st.session_state.pending_generation = False
    st.session_state.editing_index = None
    st.session_state.tool_events = []
    st.session_state.last_error = None

    st.rerun()


def open_chat(cid):
    st.session_state.conversation_id = cid
    st.session_state.messages = load_messages(
        supabase, user_id, cid
    )
    st.session_state.pending_generation = False
    st.session_state.editing_index = None
    st.session_state.tool_events = []
    st.session_state.last_error = None

    st.rerun()


def ensure_chat():
    if not st.session_state.conversation_id:
        st.session_state.conversation_id = create_conversation(
            supabase, user_id
        )


def save_all_messages():
    cid = st.session_state.conversation_id

    if not cid:
        return

    clear_conversation(supabase, user_id, cid)

    for message in st.session_state.messages:
        save_message(
            supabase,
            user_id,
            message["role"],
            message["content"],
            cid,
        )


def export_text(messages):
    output = [
        "ANI ✦ Conversation",
        "=" * 45,
        "",
    ]

    for message in messages:
        output.append(message["role"].upper())
        output.append(message["content"])
        output.append("")

    return "\n".join(output)


def export_json(messages):
    return json.dumps(
        {
            "application": "ANI ✦",
            "exported_at": datetime.now().astimezone().isoformat(),
            "messages": messages,
        },
        indent=2,
        ensure_ascii=False,
    )


def render_copy_button(content, button_id):
    safe_content = json.dumps(
        str(content),
        ensure_ascii=False,
    ).replace("</", "<\\/")

    safe_id = "".join(
        c for c in str(button_id)
        if c.isalnum() or c in "_-"
    )

    components.html(
        f"""
        <button id="copy_{safe_id}"
            style="
                background:#151e35;
                color:#e8eaff;
                border:1px solid #514477;
                border-radius:9px;
                padding:7px 13px;
                cursor:pointer;
            ">
            Copy
        </button>
        <span id="status_{safe_id}"
            style="color:#a995ff;font-size:12px;margin-left:6px">
        </span>
        <script>
        const text = {safe_content};
        const btn = document.getElementById("copy_{safe_id}");
        const status = document.getElementById("status_{safe_id}");
        btn.addEventListener("click", async () => {{
            try {{
                await navigator.clipboard.writeText(text);
                status.textContent = "Copied!";
            }} catch (e) {{
                status.textContent = "Copy unavailable";
            }}
        }});
        </script>
        """,
        height=43,
    )


# ==========================================================
# PREMIUM ANI UI
# ==========================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
    --ani-bg:#080b16;
    --ani-purple:#9b7bff;
    --ani-blue:#69a8ff;
    --ani-text:#edf0ff;
    --ani-muted:#929dbb;
    --ani-border:rgba(164,174,220,.14);
}

html,body,[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(ellipse at 50% -15%,
        rgba(111,75,205,.20),transparent 48%),
        #080b16 !important;
    color:var(--ani-text) !important;
    font-family:'DM Sans',sans-serif !important;
}

[data-testid="stHeader"] {
    background:transparent !important;
}

[data-testid="stSidebar"] {
    background:linear-gradient(180deg,#0e1426,#090d19) !important;
    border-right:1px solid var(--ani-border);
}

.block-container {
    max-width:1050px;
    padding-top:1.8rem;
    padding-bottom:7rem;
}

h1,h2,h3,h4 {
    color:var(--ani-text) !important;
    font-family:'Manrope',sans-serif !important;
}

.ani-brand {
    text-align:center;
    font-family:'Manrope',sans-serif;
    font-size:39px;
    font-weight:800;
    letter-spacing:-1.8px;
    background:linear-gradient(100deg,#fff 10%,#c5b1ff 55%,#81b6ff);
    -webkit-background-clip:text;
    -webkit-text-fill-color:transparent;
    margin-bottom:2.2rem;
}

.sidebar-brand {
    font-family:'Manrope',sans-serif;
    font-size:29px;
    font-weight:800;
    background:linear-gradient(100deg,#fff,#bca5ff,#83b8ff);
    -webkit-background-clip:text;
    -webkit-text-fill-color:transparent;
}

.sidebar-caption {
    color:var(--ani-muted);
    font-size:12px;
    margin-bottom:20px;
}

.section-label {
    color:#aeb9d8;
    font-size:10px;
    font-weight:700;
    letter-spacing:1.7px;
    text-transform:uppercase;
    margin:20px 0 10px;
}

.welcome {
    text-align:center;
    padding:3.7rem 0 2.5rem;
}

.welcome-symbol {
    font-size:70px;
    color:#bba4ff;
    text-shadow:0 0 30px rgba(155,123,255,.7);
}

.welcome-title {
    font-family:'Manrope',sans-serif;
    font-size:clamp(28px,4vw,40px);
    font-weight:750;
    color:#f2efff;
    margin-bottom:12px;
}

.welcome-caption {
    color:var(--ani-muted);
    font-size:15px;
}

div[data-testid="stChatMessage"] {
    background:linear-gradient(145deg,rgba(19,27,49,.94),rgba(13,20,37,.94)) !important;
    border:1px solid var(--ani-border) !important;
    border-radius:18px !important;
    padding:18px 21px !important;
    margin-bottom:16px !important;
}

[data-testid="stChatInput"] {
    background:#11182a !important;
    border:1px solid rgba(155,123,255,.55) !important;
    border-radius:18px !important;
}

[data-testid="stChatInput"] textarea {
    color:#edf0ff !important;
}

.stButton > button,.stDownloadButton > button {
    background:linear-gradient(120deg,#141c32,#11192d) !important;
    color:#e8eaff !important;
    border:1px solid var(--ani-border) !important;
    border-radius:11px !important;
}

.stButton > button:hover,.stDownloadButton > button:hover {
    border-color:rgba(155,123,255,.75) !important;
    color:white !important;
}

div[data-testid="stTextInput"] input,
div[data-testid="stTextArea"] textarea {
    background:#11182a !important;
    color:#edf0ff !important;
    border-color:rgba(155,123,255,.28) !important;
    border-radius:10px !important;
}

[data-testid="stExpander"] {
    border:1px solid var(--ani-border) !important;
    border-radius:12px !important;
    background:rgba(16,23,42,.4) !important;
}

hr {
    border-color:var(--ani-border) !important;
}

footer,#MainMenu {
    visibility:hidden;
}

@media(max-width:768px) {
    .block-container {
        padding-left:1rem;
        padding-right:1rem;
    }
    .ani-brand {
        font-size:32px;
    }
    .welcome {
        padding-top:2.5rem;
    }
}
</style>
""", unsafe_allow_html=True)


# ==========================================================
# SIDEBAR
# ==========================================================

with st.sidebar:

    st.markdown(
        '<div class="sidebar-brand">ANI ✦</div>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="sidebar-caption">Your intelligent AI workspace</div>',
        unsafe_allow_html=True,
    )

    account_email = st.session_state.get(
        "supabase_email", ""
    )

    if account_email:
        st.caption(f"Signed in as {account_email}")

    if st.button("Log out", use_container_width=True):
        sign_out()

    st.divider()

    if st.button(
        "＋  New conversation",
        use_container_width=True,
    ):
        create_new_chat()

    st.markdown(
        '<div class="section-label">Your conversations</div>',
        unsafe_allow_html=True,
    )

    search = st.text_input(
        "Search chats",
        placeholder="Search conversations...",
        label_visibility="collapsed",
    )

    conversations = list_conversations(
        supabase, user_id
    )

    if search.strip():
        query = search.strip().lower()
        filtered = []

        for conversation in conversations:
            title = conversation.get("title", "").lower()

            if query in title:
                filtered.append(conversation)
                continue

            old_messages = load_messages(
                supabase, user_id, conversation["id"]
            )

            if any(
                query in item.get("content", "").lower()
                for item in old_messages
            ):
                filtered.append(conversation)

        conversations = filtered

    if not conversations:
        st.caption("No conversations found.")

    for conversation in conversations:
        cid = conversation["id"]
        title = conversation.get("title") or "New Chat"

        if st.button(
            title[:34],
            key=f"conversation_{cid}",
            use_container_width=True,
        ):
            open_chat(cid)

    st.divider()

    st.markdown(
        '<div class="section-label">Preferences</div>',
        unsafe_allow_html=True,
    )

    st.session_state.temperature = st.slider(
        "Creativity",
        min_value=0.0,
        max_value=1.0,
        value=float(st.session_state.temperature),
        step=0.1,
    )

    st.session_state.max_tokens = st.select_slider(
        "Response length",
        options=[500, 1000, 1500, 2000, 3000],
        value=st.session_state.max_tokens,
        format_func=lambda value: {
            500: "Short",
            1000: "Medium",
            1500: "Balanced",
            2000: "Detailed",
            3000: "Very detailed",
        }[value],
    )

    st.divider()

    st.markdown(
        '<div class="section-label">Export</div>',
        unsafe_allow_html=True,
    )

    if st.session_state.messages:
        st.download_button(
            "↓  Export TXT",
            data=export_text(st.session_state.messages),
            file_name="ANI_conversation.txt",
            mime="text/plain",
            use_container_width=True,
        )

        st.download_button(
            "↓  Export JSON",
            data=export_json(st.session_state.messages),
            file_name="ANI_conversation.json",
            mime="application/json",
            use_container_width=True,
        )

    if st.button(
        "Clear current conversation",
        use_container_width=True,
    ):
        if st.session_state.conversation_id:
            clear_conversation(
                supabase,
                user_id,
                st.session_state.conversation_id,
            )

        st.session_state.messages = []
        st.session_state.pending_generation = False
        st.session_state.tool_events = []
        st.session_state.last_error = None
        st.rerun()

    with st.expander("History management"):
        if st.button(
            "Delete all chat history",
            use_container_width=True,
        ):
            delete_all_history(supabase, user_id)

            st.session_state.conversation_id = None
            st.session_state.messages = []
            st.session_state.pending_generation = False
            st.session_state.tool_events = []
            st.session_state.last_error = None
            st.rerun()


# ==========================================================
# MAIN HEADER
# ==========================================================

st.markdown(
    '<div class="ani-brand">ANI ✦</div>',
    unsafe_allow_html=True,
)

if not st.session_state.messages:
    st.markdown("""
    <div class="welcome">
        <div class="welcome-symbol">✦</div>
        <div class="welcome-title">How can I help you today?</div>
        <div class="welcome-caption">
            Your intelligent AI assistant, powered by Groq.
        </div>
    </div>
    """, unsafe_allow_html=True)


# ==========================================================
# DISPLAY CHAT
# ==========================================================

for index, message in enumerate(st.session_state.messages):

    role = message["role"]
    content = message["content"]

    with st.chat_message(role):
        st.markdown(content)

        if role == "user":
            edit_col, copy_col, empty_col = st.columns([1, 1, 8])

            with edit_col:
                if st.button("Edit", key=f"edit_{index}"):
                    st.session_state.editing_index = index
                    st.rerun()

            with copy_col:
                render_copy_button(content, f"user_{index}")

        elif role == "assistant":
            copy_col, regenerate_col, delete_col, empty_col = (
                st.columns([1.2, 1.5, 1, 6.3])
            )

            with copy_col:
                render_copy_button(content, f"assistant_{index}")

            with regenerate_col:
                if index == len(st.session_state.messages) - 1:
                    if st.button("Regenerate", key=f"regenerate_{index}"):
                        st.session_state.messages.pop()
                        save_all_messages()
                        st.session_state.pending_generation = True
                        st.session_state.last_error = None
                        st.rerun()

            with delete_col:
                if st.button("Delete", key=f"delete_{index}"):
                    st.session_state.messages.pop(index)
                    save_all_messages()
                    st.rerun()


# ==========================================================
# EDIT MESSAGE
# ==========================================================

if st.session_state.editing_index is not None:

    edit_index = st.session_state.editing_index

    if edit_index < len(st.session_state.messages):

        st.markdown("#### Edit message")

        updated_text = st.text_area(
            "Your message",
            value=st.session_state.messages[edit_index]["content"],
            key=f"editor_{edit_index}",
            label_visibility="collapsed",
            height=120,
        )

        save_col, cancel_col = st.columns(2)

        with save_col:
            if st.button(
                "Save and regenerate",
                type="primary",
                use_container_width=True,
            ):
                if updated_text.strip():
                    updated_messages = (
                        st.session_state.messages[:edit_index]
                    )

                    updated_messages.append({
                        "role": "user",
                        "content": updated_text.strip(),
                    })

                    st.session_state.messages = updated_messages
                    save_all_messages()

                    st.session_state.editing_index = None
                    st.session_state.pending_generation = True
                    st.session_state.last_error = None
                    st.rerun()
                else:
                    st.warning("Message cannot be empty.")

        with cancel_col:
            if st.button("Cancel", use_container_width=True):
                st.session_state.editing_index = None
                st.rerun()


# ==========================================================
# CHAT INPUT
# ==========================================================

prompt = st.chat_input(
    "Message ANI...",
    key="ani_chat_input",
)

if prompt and prompt.strip():

    ensure_chat()

    clean_prompt = prompt.strip()

    st.session_state.messages.append({
        "role": "user",
        "content": clean_prompt,
    })

    save_message(
        supabase,
        user_id,
        "user",
        clean_prompt,
        st.session_state.conversation_id,
    )

    st.session_state.pending_generation = True
    st.session_state.last_error = None
    st.rerun()


# ==========================================================
# GROQ STREAMING RESPONSE
# ==========================================================

if st.session_state.pending_generation:

    ensure_chat()

    st.session_state.pending_generation = False
    st.session_state.tool_events = []
    st.session_state.last_error = None

    latest_question = next(
        (
            item["content"]
            for item in reversed(st.session_state.messages)
            if item["role"] == "user"
        ),
        None,
    )

    if latest_question:

        try:
            response_text = ""

            with st.chat_message("assistant"):

                with st.status(
                    "ANI ✦ is thinking...",
                    expanded=False,
                ) as thinking_status:

                    generation_history = [
                        {
                            "role": item["role"],
                            "content": item["content"],
                        }
                        for item in st.session_state.messages
                    ]

                    def handle_tool_event(event):
                        if isinstance(event, dict):
                            st.session_state.tool_events.append(event)

                    thinking_status.update(
                        label="ANI ✦ is generating...",
                        state="running",
                        expanded=False,
                    )

                    response_placeholder = st.empty()

                    response_stream = generate_streaming_response(
                        generation_history,
                        temperature=st.session_state.temperature,
                        max_completion_tokens=st.session_state.max_tokens,
                        on_tool_event=handle_tool_event,
                    )

                    for chunk in response_stream:
                        if chunk:
                            response_text += chunk
                            response_placeholder.markdown(
                                response_text + "▌"
                            )

                    if not response_text.strip():
                        response_text = (
                            "I couldn't generate a response. "
                            "Please try again."
                        )

                    response_placeholder.empty()

                    thinking_status.update(
                        label="ANI ✦ response ready",
                        state="complete",
                        expanded=False,
                    )

                st.markdown(response_text)

            st.session_state.messages.append({
                "role": "assistant",
                "content": response_text,
            })

            save_message(
                supabase,
                user_id,
                "assistant",
                response_text,
                st.session_state.conversation_id,
            )

            st.rerun()

        except Exception as error:

            st.session_state.last_error = str(error)[:1000]

            friendly_message = (
                "Sorry, I couldn't complete that response. "
                "Please try again. If the issue continues, "
                "check your connection or API configuration."
            )

            st.session_state.messages.append({
                "role": "assistant",
                "content": friendly_message,
            })

            save_message(
                supabase,
                user_id,
                "assistant",
                friendly_message,
                st.session_state.conversation_id,
            )

            st.rerun()


# ==========================================================
# ERROR DETAILS
# ==========================================================

if st.session_state.last_error:
    with st.expander("Troubleshooting details"):
        st.caption("Technical error information:")
        st.code(
            st.session_state.last_error,
            language="text",
        )


# ==========================================================
# AGENT TOOL ACTIVITY
# ==========================================================

if st.session_state.tool_events:
    with st.expander("ANI agent activity"):
        for event in st.session_state.tool_events:
            st.caption(
                f"ANI · {event.get('tool', 'Tool')} · "
                f"{event.get('type', event.get('phase', ''))}"
            )


# ==========================================================
# FOOTER
# ==========================================================

st.markdown("""
<div style="
    text-align:center;
    color:#697493;
    font-size:11px;
    padding:35px 0 10px 0;
">
    ANI ✦ · Intelligent conversations, thoughtfully designed
</div>
""", unsafe_allow_html=True)
