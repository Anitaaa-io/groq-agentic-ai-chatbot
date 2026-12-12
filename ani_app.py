
import hashlib
import html
import json
import re
import sqlite3
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse

import streamlit as st
import streamlit.components.v1 as components

from pypdf import PdfReader
from docx import Document

from chatbot import generate_streaming_response

from memory import (
    init_db,
    create_conversation,
    list_conversations,
    save_message,
    load_messages,
    clear_conversation,
    delete_all_history,
)

from document_engine import (
    init_document_db,
    add_document,
    search_documents,
    list_documents,
    delete_document,
)


# ==========================================================
# ANI ✦ PREMIUM EDITION
# ==========================================================

BASE_DIR = Path(__file__).resolve().parent
CHAT_DB = BASE_DIR / "chatbot_memory.db"

st.set_page_config(
    page_title="ANI ✦",
    page_icon="✦",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
init_document_db()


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
    "sources": [],
    "tool_events": [],
    "processed_uploads": set(),
    "last_error": None,
}

for key, value in DEFAULTS.items():
    if key not in st.session_state:
        st.session_state[key] = value


# ==========================================================
# DATABASE HELPERS
# ==========================================================

def db_connection():
    connection = sqlite3.connect(CHAT_DB)
    connection.row_factory = sqlite3.Row
    return connection


def rename_conversation(conversation_id, title):
    title = title.strip()[:60]

    if not title:
        return

    with db_connection() as connection:
        connection.execute(
            "UPDATE conversations SET title = ? WHERE id = ?",
            (title, conversation_id),
        )


def create_new_chat():
    cid = create_conversation()

    st.session_state.conversation_id = cid
    st.session_state.messages = []
    st.session_state.pending_generation = False
    st.session_state.editing_index = None
    st.session_state.sources = []
    st.session_state.tool_events = []
    st.session_state.last_error = None

    st.rerun()


def open_chat(cid):
    st.session_state.conversation_id = cid
    st.session_state.messages = load_messages(cid)
    st.session_state.pending_generation = False
    st.session_state.editing_index = None
    st.session_state.sources = []
    st.session_state.tool_events = []
    st.session_state.last_error = None

    st.rerun()


def ensure_chat():
    if not st.session_state.conversation_id:
        st.session_state.conversation_id = create_conversation()


def save_all_messages():
    cid = st.session_state.conversation_id

    if not cid:
        return

    clear_conversation(cid)

    for message in st.session_state.messages:
        save_message(
            message["role"],
            message["content"],
            cid,
        )


# ==========================================================
# SMART MESSAGE DETECTION
# ==========================================================

def is_simple_chat(message):
    """
    Detect greetings and casual messages.
    These messages do not need document retrieval.
    """

    text = message.lower().strip()
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)

    simple_messages = {
        "hi",
        "hii",
        "hiii",
        "hiiii",
        "hello",
        "helloo",
        "hey",
        "heyy",
        "heyyy",
        "hlo",
        "hloo",
        "hlooo",
        "good morning",
        "good afternoon",
        "good evening",
        "good night",
        "how are you",
        "how are u",
        "how are you doing",
        "whats up",
        "what is up",
        "thank you",
        "thanks",
        "thx",
        "bye",
        "goodbye",
        "see you",
        "see ya",
        "who are you",
        "what is your name",
        "nice to meet you",
    }

    return text in simple_messages


# ==========================================================
# REAL CLIPBOARD COPY
# ==========================================================

def render_copy_button(content, button_id):

    safe_content = json.dumps(
        str(content),
        ensure_ascii=False,
    ).replace("</", "<\\/")

    safe_id = re.sub(
        r"[^a-zA-Z0-9_-]",
        "",
        str(button_id),
    )

    component_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <style>
        * {{
            box-sizing: border-box;
        }}

        body {{
            margin: 0;
            padding: 2px 0;
            background: transparent;
            font-family: Arial, sans-serif;
        }}

        .copy-button {{
            height: 36px;
            padding: 0 15px;
            border-radius: 10px;
            border: 1px solid rgba(155,123,255,.35);
            background: #151e35;
            color: #e8eaff;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all .2s ease;
        }}

        .copy-button:hover {{
            background: #292044;
            border-color: #9b7bff;
            color: white;
        }}

        .copy-status {{
            margin-left: 8px;
            font-size: 12px;
            color: #a995ff;
        }}
    </style>
    </head>

    <body>
        <button
            id="copy_{safe_id}"
            class="copy-button"
            type="button"
        >
            Copy
        </button>

        <span
            id="status_{safe_id}"
            class="copy-status"
            aria-live="polite"
        ></span>

        <script>
            const copyText = {safe_content};

            const copyButton = document.getElementById(
                "copy_{safe_id}"
            );

            const status = document.getElementById(
                "status_{safe_id}"
            );

            copyButton.addEventListener("click", async function() {{

                status.textContent = "";

                try {{

                    if (
                        navigator.clipboard &&
                        window.isSecureContext
                    ) {{
                        await navigator.clipboard.writeText(copyText);
                        status.textContent = "Copied!";
                        return;
                    }}

                    throw new Error("Clipboard API unavailable");

                }} catch (error) {{

                    try {{

                        const textarea = document.createElement("textarea");

                        textarea.value = copyText;
                        textarea.setAttribute("readonly", "");

                        textarea.style.position = "fixed";
                        textarea.style.left = "-9999px";
                        textarea.style.top = "0";

                        document.body.appendChild(textarea);

                        textarea.focus();
                        textarea.select();

                        textarea.setSelectionRange(
                            0,
                            textarea.value.length
                        );

                        const copied = document.execCommand("copy");

                        document.body.removeChild(textarea);

                        status.textContent = copied
                            ? "Copied!"
                            : "Copy blocked by browser";

                    }} catch (fallbackError) {{
                        status.textContent = "Copy unavailable";
                    }}
                }}
            }});
        </script>
    </body>
    </html>
    """

    components.html(
        component_html,
        height=45,
        scrolling=False,
    )


# ==========================================================
# WEB SOURCE RENDERING
# ==========================================================

def valid_http_url(url):

    try:
        parsed = urlparse(url.strip())

        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.netloc)
        )

    except Exception:
        return False


def render_ani_response(response):

    if not response:
        return

    lines = response.splitlines()

    source_heading_pattern = re.compile(
        r"^\s*(?:#{1,3}\s*)?(?:\*\*)?sources(?:\*\*)?\s*:?\s*$",
        re.IGNORECASE,
    )

    markdown_link_pattern = re.compile(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)"
    )

    raw_url_pattern = re.compile(
        r"(?:URL:\s*)?(https?://[^\s<>\])]+)"
    )

    main_lines = []
    source_lines = []
    inside_sources = False

    for line in lines:

        if source_heading_pattern.match(line.strip()):
            inside_sources = True
            continue

        if inside_sources and re.match(
            r"^\s*#{1,3}\s+\S",
            line,
        ):
            inside_sources = False

        if inside_sources:
            source_lines.append(line)
        else:
            main_lines.append(line)

    if not source_lines:
        st.markdown(response)
        return

    main_response = "\n".join(main_lines).strip()

    if main_response:
        st.markdown(main_response)

    collected_sources = []
    seen_urls = set()

    for line in source_lines:

        markdown_matches = markdown_link_pattern.findall(line)

        if markdown_matches:

            for title, url in markdown_matches:

                url = url.rstrip(".,;")

                if valid_http_url(url) and url not in seen_urls:
                    collected_sources.append(
                        (title.strip(), url)
                    )
                    seen_urls.add(url)

            continue

        raw_matches = raw_url_pattern.findall(line)

        for url in raw_matches:

            url = url.rstrip(".,;")

            if valid_http_url(url) and url not in seen_urls:
                collected_sources.append(
                    (
                        f"Source {len(collected_sources) + 1}",
                        url,
                    )
                )
                seen_urls.add(url)

    if collected_sources:

        st.markdown("---")
        st.markdown("**Sources**")

        for index, (title, url) in enumerate(
            collected_sources,
            start=1,
        ):

            st.markdown(
                f'<div class="source-card">'
                f'<strong>{index}. {html.escape(title)}</strong><br>'
                f'<a href="{html.escape(url, quote=True)}" '
                f'target="_blank" rel="noopener noreferrer">'
                f'{html.escape(url)}</a>'
                f'</div>',
                unsafe_allow_html=True,
            )

    else:

        st.caption(
            "No clickable source URLs were included in this answer."
        )


# ==========================================================
# DOCUMENT PROCESSING
# ==========================================================

def extract_document(uploaded_file):

    extension = Path(uploaded_file.name).suffix.lower()
    pages = []

    if extension == ".pdf":

        reader = PdfReader(uploaded_file)

        for page_number, page in enumerate(
            reader.pages,
            start=1,
        ):

            content = page.extract_text() or ""

            if content.strip():

                pages.append({
                    "page": page_number,
                    "text": content,
                })

    elif extension == ".docx":

        document = Document(uploaded_file)

        content = "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        )

        if content.strip():

            pages.append({
                "page": None,
                "text": content,
            })

    elif extension == ".txt":

        raw = uploaded_file.getvalue()

        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            content = raw.decode("latin-1")

        if content.strip():

            pages.append({
                "page": None,
                "text": content,
            })

    else:

        raise ValueError(
            "Unsupported document format."
        )

    if not pages:

        raise ValueError(
            "No readable text found in this document."
        )

    return pages


def process_document(uploaded_file):

    signature = hashlib.sha256(
        uploaded_file.getvalue()
    ).hexdigest()

    if signature in st.session_state.processed_uploads:

        return "Already processed in this session."

    pages = extract_document(uploaded_file)

    result = add_document(
        uploaded_file.name,
        pages,
    )

    st.session_state.processed_uploads.add(signature)

    if result["status"] == "duplicate":

        return (
            "This document already exists in your knowledge base."
        )

    return (
        f"Successfully indexed {result['chunks']} chunks."
    )


# ==========================================================
# FAST DOCUMENT RETRIEVAL
# ==========================================================

def retrieve_document_context(question, available_documents=None):
    """
    Retrieve document context only when necessary.

    Greetings and casual messages skip semantic search.
    Empty knowledge bases skip embedding generation.
    Actual document questions retain semantic retrieval.
    """

    if not question or not question.strip():
        return "", []

    if is_simple_chat(question):
        return "", []

    if not available_documents:
        return "", []

    results = search_documents(
        question,
        limit=5,
    )

    relevant = [
        item
        for item in results
        if item.get("score", 0) >= 0.25
    ]

    context = []

    for index, item in enumerate(relevant, start=1):

        filename = item.get(
            "filename",
            "Document",
        )

        page = item.get("page")
        content = item.get("content", "")

        page_text = (
            f", page {page}"
            if page is not None
            else ""
        )

        context.append(
            f"[Source {index}: {filename}{page_text}]\n{content}"
        )

    return "\n\n".join(context), relevant


# ==========================================================
# EXPORT HELPERS
# ==========================================================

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


# ==========================================================
# PREMIUM PURPLE + BLUE UI
# ==========================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
    --ani-bg: #080b16;
    --ani-panel: #10172a;
    --ani-panel2: #151e35;
    --ani-purple: #9b7bff;
    --ani-blue: #69a8ff;
    --ani-text: #edf0ff;
    --ani-muted: #929dbb;
    --ani-border: rgba(164,174,220,.14);
}

html, body, [data-testid="stAppViewContainer"] {
    background:
        radial-gradient(ellipse at 50% -15%,
            rgba(111,75,205,.20), transparent 48%),
        radial-gradient(ellipse at 100% 70%,
            rgba(50,105,190,.08), transparent 40%),
        var(--ani-bg) !important;
    color: var(--ani-text) !important;
    font-family: 'DM Sans', sans-serif !important;
}

[data-testid="stHeader"] {
    background: transparent !important;
}

[data-testid="stSidebar"] {
    background: linear-gradient(180deg,#0e1426,#090d19) !important;
    border-right: 1px solid var(--ani-border);
}

[data-testid="stSidebar"] > div:first-child {
    padding-top: 1.2rem;
}

.block-container {
    max-width: 1050px;
    padding-top: 1.8rem;
    padding-bottom: 7rem;
}

h1, h2, h3, h4 {
    color: var(--ani-text) !important;
    font-family: 'Manrope',sans-serif !important;
}

p, li, label, [data-testid="stMarkdownContainer"] {
    color: inherit;
}

.ani-brand {
    text-align: center;
    font-family: 'Manrope',sans-serif;
    font-size: 39px;
    font-weight: 800;
    letter-spacing: -1.8px;
    background: linear-gradient(
        100deg,#ffffff 10%,#c5b1ff 55%,#81b6ff 100%
    );
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0 auto 2.2rem auto;
    animation: brandAppear .9s ease both;
}

.sidebar-brand {
    font-family: 'Manrope',sans-serif;
    font-size: 29px;
    font-weight: 800;
    letter-spacing: -1px;
    background: linear-gradient(100deg,#fff,#bca5ff,#83b8ff);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}

.sidebar-caption {
    color: var(--ani-muted);
    font-size: 12px;
    margin-top: 2px;
    margin-bottom: 22px;
}

.section-label {
    color: #aeb9d8;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.7px;
    text-transform: uppercase;
    margin: 20px 0 10px 0;
}

.welcome {
    text-align: center;
    padding: 3.7rem 0 2.5rem 0;
    animation: welcomeAppear 1s ease both;
}

.welcome-symbol {
    display: inline-block;
    font-size: 70px;
    line-height: 1.1;
    color: #bba4ff;
    text-shadow:
        0 0 14px rgba(155,123,255,.8),
        0 0 35px rgba(120,85,255,.55),
        0 0 70px rgba(100,130,255,.2);
    animation: sparkleFloat 3s ease-in-out infinite;
    margin-bottom: 22px;
}

.welcome-title {
    font-family: 'Manrope',sans-serif;
    font-size: clamp(28px,4vw,40px);
    font-weight: 750;
    letter-spacing: -1.3px;
    color: #f2efff;
    margin-bottom: 12px;
}

.welcome-caption {
    color: var(--ani-muted);
    font-size: 15px;
}

@keyframes sparkleFloat {
    0%,100% {
        transform: translateY(0) scale(1);
        text-shadow: 0 0 15px rgba(155,123,255,.65),
                     0 0 38px rgba(120,85,255,.35);
    }
    50% {
        transform: translateY(-9px) scale(1.06);
        text-shadow: 0 0 25px rgba(155,123,255,.95),
                     0 0 60px rgba(105,145,255,.55);
    }
}

@keyframes welcomeAppear {
    from { opacity: 0; transform: translateY(16px); }
    to { opacity: 1; transform: translateY(0); }
}

@keyframes brandAppear {
    from { opacity: 0; transform: translateY(-8px); }
    to { opacity: 1; transform: translateY(0); }
}

div[data-testid="stChatMessage"] {
    background: linear-gradient(
        145deg,rgba(19,27,49,.94),rgba(13,20,37,.94)
    ) !important;
    border: 1px solid var(--ani-border) !important;
    border-radius: 18px !important;
    padding: 18px 21px !important;
    margin-bottom: 16px !important;
    box-shadow: 0 8px 26px rgba(0,0,0,.10);
    animation: messageAppear .35s ease both;
}

@keyframes messageAppear {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
}

[data-testid="stChatInput"] {
    background: #11182a !important;
    border: 1px solid rgba(155,123,255,.55) !important;
    border-radius: 18px !important;
    box-shadow: 0 0 24px rgba(115,82,220,.13) !important;
    transition: border .2s ease, box-shadow .2s ease !important;
}

[data-testid="stChatInput"]:focus-within {
    border: 1px solid #9b7bff !important;
    box-shadow:
        0 0 0 1px rgba(155,123,255,.22),
        0 0 28px rgba(105,145,255,.22) !important;
}

[data-testid="stChatInput"] textarea {
    color: #edf0ff !important;
    caret-color: #a98bff !important;
}

[data-testid="stChatInput"] textarea::placeholder {
    color: #8995b5 !important;
}

[data-testid="stChatInputSubmitButton"] {
    background: linear-gradient(135deg,#8d68f5,#527fe8) !important;
    color: white !important;
    border: none !important;
    border-radius: 12px !important;
    transition: all .2s ease !important;
}

[data-testid="stChatInputSubmitButton"]:hover {
    background: linear-gradient(135deg,#a184ff,#6b9eff) !important;
    box-shadow: 0 0 18px rgba(140,110,255,.45) !important;
    transform: scale(1.04);
}

[data-testid="stChatInputSubmitButton"] svg {
    fill: white !important;
    color: white !important;
    stroke: white !important;
}

.stButton > button,
.stDownloadButton > button {
    background: linear-gradient(
        120deg,rgba(20,28,50,.95),rgba(17,25,45,.95)
    ) !important;
    color: #e8eaff !important;
    border: 1px solid var(--ani-border) !important;
    border-radius: 11px !important;
    transition: all .2s ease !important;
}

.stButton > button:hover,
.stDownloadButton > button:hover {
    border-color: rgba(155,123,255,.75) !important;
    color: white !important;
    background: linear-gradient(
        120deg,rgba(95,67,170,.28),rgba(53,100,175,.22)
    ) !important;
    box-shadow: 0 0 15px rgba(130,100,255,.12);
}

.stButton > button:focus,
.stDownloadButton > button:focus {
    box-shadow: 0 0 0 2px rgba(155,123,255,.28) !important;
}

div[data-testid="stTextInput"] input,
div[data-testid="stTextArea"] textarea,
div[data-testid="stSelectbox"] div[data-baseweb="select"] {
    background: #11182a !important;
    color: #edf0ff !important;
    border-color: rgba(155,123,255,.28) !important;
    border-radius: 10px !important;
}

div[data-testid="stTextInput"] input:focus,
div[data-testid="stTextArea"] textarea:focus {
    border-color: #9b7bff !important;
    box-shadow: 0 0 0 1px rgba(155,123,255,.2) !important;
}

div[data-testid="stSlider"] [data-baseweb="slider"] div[role="slider"] {
    background: #a58aff !important;
    border-color: #a58aff !important;
}

[data-testid="stFileUploader"] {
    background: rgba(16,23,42,.55) !important;
    border: 1px dashed rgba(155,123,255,.45) !important;
    border-radius: 13px !important;
}

[data-testid="stExpander"] {
    border: 1px solid var(--ani-border) !important;
    border-radius: 12px !important;
    background: rgba(16,23,42,.4) !important;
}

.source-card {
    background: rgba(20,28,50,.8);
    border: 1px solid var(--ani-border);
    border-radius: 12px;
    padding: 13px 15px;
    margin: 9px 0;
    color: #e1e7ff;
    font-size: 13px;
    overflow-wrap: anywhere;
    transition: border .2s ease, transform .2s ease;
}

.source-card:hover {
    border-color: rgba(155,123,255,.48);
    transform: translateY(-1px);
}

.source-card a {
    color: #a995ff !important;
    text-decoration: none !important;
}

.source-card a:hover {
    color: #83b8ff !important;
    text-decoration: underline !important;
}

.source-meta {
    color: #929dbb;
    font-size: 11px;
    margin-top: 5px;
}

hr {
    border-color: var(--ani-border) !important;
}

footer, #MainMenu {
    visibility: hidden;
}

[data-testid="stStatusWidget"] {
    background: #151e35 !important;
}

.stAlert {
    border-radius: 12px !important;
}

@media (max-width: 768px) {
    .block-container {
        padding-left: 1rem;
        padding-right: 1rem;
    }

    .ani-brand {
        font-size: 32px;
    }

    .welcome {
        padding-top: 2.5rem;
    }

    .welcome-symbol {
        font-size: 58px;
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

    conversations = list_conversations()

    if search.strip():

        query = search.strip().lower()
        filtered = []

        for conversation in conversations:

            title = conversation.get(
                "title",
                "",
            ).lower()

            if query in title:
                filtered.append(conversation)
                continue

            old_messages = load_messages(
                conversation["id"]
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
        '<div class="section-label">Knowledge base</div>',
        unsafe_allow_html=True,
    )

    uploads = st.file_uploader(
        "Upload documents",
        type=["pdf", "docx", "txt"],
        accept_multiple_files=True,
        help="Upload files to use them in document-based conversations.",
    )

    if uploads:

        for uploaded_file in uploads:

            try:

                with st.spinner(
                    f"Processing {uploaded_file.name}..."
                ):

                    result = process_document(
                        uploaded_file
                    )

                st.success(
                    f"{uploaded_file.name}: {result}"
                )

            except Exception as error:

                st.error(
                    f"Could not process {uploaded_file.name}."
                )

                with st.expander("Technical details"):
                    st.code(str(error))

    # Load the document list once per Streamlit run.
    # The same list is reused during response generation.
    documents = list_documents()

    if documents:

        with st.expander(
            f"Stored documents ({len(documents)})"
        ):

            for document in documents:

                left, right = st.columns([5, 1])

                with left:

                    st.caption(
                        document["filename"]
                    )

                    st.caption(
                        f'{document["chunk_count"]} searchable chunks'
                    )

                with right:

                    if st.button(
                        "×",
                        key=f"remove_document_{document['id']}",
                    ):

                        delete_document(
                            document["id"]
                        )

                        st.rerun()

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
            data=export_text(
                st.session_state.messages
            ),
            file_name="ANI_conversation.txt",
            mime="text/plain",
            use_container_width=True,
        )

        st.download_button(
            "↓  Export JSON",
            data=export_json(
                st.session_state.messages
            ),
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
                st.session_state.conversation_id
            )

        st.session_state.messages = []
        st.session_state.sources = []
        st.session_state.pending_generation = False
        st.session_state.tool_events = []
        st.session_state.last_error = None

        st.rerun()

    with st.expander("History management"):

        if st.button(
            "Delete all chat history",
            use_container_width=True,
        ):

            delete_all_history()

            st.session_state.conversation_id = None
            st.session_state.messages = []
            st.session_state.pending_generation = False
            st.session_state.sources = []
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

for index, message in enumerate(
    st.session_state.messages
):

    role = message["role"]
    content = message["content"]

    with st.chat_message(role):

        if role == "assistant":
            render_ani_response(content)
        else:
            st.markdown(content)

        if role == "user":

            edit_col, copy_col, empty_col = st.columns(
                [1, 1, 8]
            )

            with edit_col:

                if st.button(
                    "Edit",
                    key=f"edit_{index}",
                ):

                    st.session_state.editing_index = index
                    st.rerun()

            with copy_col:

                render_copy_button(
                    content,
                    f"user_{index}",
                )

        elif role == "assistant":

            (
                copy_col,
                regenerate_col,
                delete_col,
                empty_col,
            ) = st.columns(
                [1.2, 1.5, 1, 6.3]
            )

            with copy_col:

                render_copy_button(
                    content,
                    f"assistant_{index}",
                )

            with regenerate_col:

                if index == len(st.session_state.messages) - 1:

                    if st.button(
                        "Regenerate",
                        key=f"regenerate_{index}",
                    ):

                        st.session_state.messages.pop()

                        save_all_messages()

                        st.session_state.sources = []
                        st.session_state.pending_generation = True
                        st.session_state.last_error = None

                        st.rerun()

            with delete_col:

                if st.button(
                    "Delete",
                    key=f"delete_{index}",
                ):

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

                    st.session_state.sources = []
                    st.session_state.editing_index = None
                    st.session_state.pending_generation = True
                    st.session_state.last_error = None

                    st.rerun()

                else:

                    st.warning(
                        "Message cannot be empty."
                    )

        with cancel_col:

            if st.button(
                "Cancel",
                use_container_width=True,
            ):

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

    user_message = {
        "role": "user",
        "content": clean_prompt,
    }

    st.session_state.messages.append(
        user_message
    )

    save_message(
        "user",
        clean_prompt,
        st.session_state.conversation_id,
    )

    st.session_state.pending_generation = True
    st.session_state.sources = []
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
            for item in reversed(
                st.session_state.messages
            )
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

                    # Skip retrieval for greetings.
                    # Skip retrieval if the knowledge base is empty.
                    # Search documents only when useful.

                    document_context, matched_sources = (
                        retrieve_document_context(
                            latest_question,
                            available_documents=documents,
                        )
                    )

                    st.session_state.sources = matched_sources

                    generation_history = [
                        {
                            "role": item["role"],
                            "content": item["content"],
                        }
                        for item in st.session_state.messages
                    ]

                    if document_context:

                        generation_history[-1]["content"] += (
                            "\n\n"
                            "Use this retrieved document context when relevant. "
                            "Mention the source filename and page in your answer. "
                            "If the answer is not supported by the context, say so. "
                            "Do not invent document information.\n\n"
                            + document_context
                        )

                    def handle_tool_event(event):

                        if isinstance(event, dict):

                            st.session_state.tool_events.append(
                                event
                            )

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

                    # Display each token as soon as it arrives.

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

                render_ani_response(
                    response_text
                )

            # Save assistant response.

            assistant_message = {
                "role": "assistant",
                "content": response_text,
            }

            st.session_state.messages.append(
                assistant_message
            )

            save_message(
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

        st.caption(
            "Technical error information for debugging:"
        )

        st.code(
            st.session_state.last_error,
            language="text",
        )


# ==========================================================
# DOCUMENT SOURCES
# ==========================================================

if st.session_state.sources:

    with st.expander(
        f"Document sources ({len(st.session_state.sources)})"
    ):

        for source in st.session_state.sources:

            filename = html.escape(
                source.get("filename", "Document")
            )

            page = source.get("page")
            score = source.get("score", 0)

            content = html.escape(
                source.get("content", "")[:650]
            )

            page_label = (
                f"Page {page}"
                if page is not None
                else "Document"
            )

            st.markdown(
                f"""
                <div class="source-card">
                    <strong>{filename}</strong>
                    <div class="source-meta">
                        {page_label} · Relevance {score:.2f}
                    </div>
                    <p>{content}</p>
                </div>
                """,
                unsafe_allow_html=True,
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
