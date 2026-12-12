
import os
import hashlib
import base64
from datetime import datetime, timedelta, timezone

import streamlit as st
import extra_streamlit_components as stx

from dotenv import load_dotenv
from supabase import create_client
from cryptography.fernet import Fernet, InvalidToken

load_dotenv()

ACCESS_COOKIE = "ani_access_token"
REFRESH_COOKIE = "ani_refresh_token"
COOKIE_MANAGER_KEY = "ani_cookie_manager"


# =========================================================
# SETTINGS
# =========================================================

def get_setting(name):
    try:
        value = st.secrets.get(name)
        if value:
            return str(value).strip()
    except Exception:
        pass

    return os.getenv(name, "").strip()


# =========================================================
# TOKEN ENCRYPTION
# =========================================================

cookie_password = get_setting("COOKIE_PASSWORD")

if not cookie_password or len(cookie_password) < 32:
    st.error("COOKIE_PASSWORD must be at least 32 characters.")
    st.stop()

digest = hashlib.sha256(
    cookie_password.encode("utf-8")
).digest()

fernet = Fernet(base64.urlsafe_b64encode(digest))


def encrypt_token(token):
    return fernet.encrypt(
        token.encode("utf-8")
    ).decode("utf-8")


def decrypt_token(token):
    if not token:
        return None

    try:
        return fernet.decrypt(
            token.encode("utf-8")
        ).decode("utf-8")

    except (InvalidToken, ValueError, TypeError):
        return None


# =========================================================
# COOKIE MANAGER
# =========================================================

cookie_manager = stx.CookieManager(key=COOKIE_MANAGER_KEY)


def read_auth_cookies():
    try:
        cookies = cookie_manager.get_all(
            key="read_ani_auth_cookies"
        )

        if not isinstance(cookies, dict):
            return None, None

        access = decrypt_token(
            cookies.get(ACCESS_COOKIE)
        )

        refresh = decrypt_token(
            cookies.get(REFRESH_COOKIE)
        )

        return access, refresh

    except Exception:
        return None, None


def save_auth_cookies(session):
    expiry = datetime.now(timezone.utc) + timedelta(days=30)

    cookie_manager.set(
        ACCESS_COOKIE,
        encrypt_token(session.access_token),
        key="save_ani_access_cookie",
        path="/",
        expires_at=expiry,
        same_site="lax",
    )

    cookie_manager.set(
        REFRESH_COOKIE,
        encrypt_token(session.refresh_token),
        key="save_ani_refresh_cookie",
        path="/",
        expires_at=expiry,
        same_site="lax",
    )


def clear_auth_cookies():
    try:
        cookie_manager.delete(
            ACCESS_COOKIE,
            key="delete_ani_access_cookie",
        )
    except Exception:
        pass

    try:
        cookie_manager.delete(
            REFRESH_COOKIE,
            key="delete_ani_refresh_cookie",
        )
    except Exception:
        pass


# =========================================================
# SESSION HELPERS
# =========================================================

def set_session_state(session, user):
    st.session_state["supabase_access_token"] = (
        session.access_token
    )

    st.session_state["supabase_refresh_token"] = (
        session.refresh_token
    )

    st.session_state["supabase_user_id"] = user.id
    st.session_state["supabase_email"] = user.email


def store_session(session, user):
    set_session_state(session, user)

    try:
        save_auth_cookies(session)
        st.session_state.pop("cookie_save_error", None)
        return True

    except Exception as error:
        st.session_state["cookie_save_error"] = str(error)
        return False


def clear_session_state():
    keys = (
        "supabase_client",
        "supabase_access_token",
        "supabase_refresh_token",
        "supabase_user_id",
        "supabase_email",
        "conversation_id",
        "messages",
        "processed_uploads",
        "sources",
        "tool_events",
        "editing_index",
        "pending_generation",
        "last_error",
    )

    for key in keys:
        st.session_state.pop(key, None)


# =========================================================
# SUPABASE CLIENT AND SESSION RESTORE
# =========================================================

def get_supabase_client():

    existing = st.session_state.get("supabase_client")

    if existing is not None:
        return existing

    url = get_setting("SUPABASE_URL")
    key = get_setting("SUPABASE_KEY")

    if not url or not key:
        st.error("Supabase configuration is missing.")
        st.stop()

    client = create_client(url, key)

    access = st.session_state.get(
        "supabase_access_token"
    )

    refresh = st.session_state.get(
        "supabase_refresh_token"
    )

    # Restore tokens from browser cookies after refresh.
    if not access or not refresh:
        access, refresh = read_auth_cookies()

    if access and refresh:
        try:
            response = client.auth.set_session(
                access,
                refresh,
            )

            if response.session and response.user:
                set_session_state(
                    response.session,
                    response.user,
                )

                # Save rotated tokens if Supabase refreshed them.
                if (
                    response.session.access_token != access
                    or response.session.refresh_token != refresh
                ):
                    save_auth_cookies(response.session)

        except Exception:
            clear_session_state()
            clear_auth_cookies()

    st.session_state["supabase_client"] = client

    return client


# =========================================================
# LOGOUT
# =========================================================

def sign_out():

    client = st.session_state.get("supabase_client")

    if client:
        try:
            client.auth.sign_out()
        except Exception:
            pass

    clear_auth_cookies()
    clear_session_state()

    st.rerun()


# =========================================================
# LOGIN PAGE UI
# =========================================================

def render_login_page(client):

    st.markdown(
        """
        <div style="text-align:center;padding:45px 0 20px 0;">
            <div style="font-size:48px;font-weight:800;letter-spacing:-2px;">
                ANI <span style="color:#a78bfa;">✦</span>
            </div>
            <div style="color:#929bb5;font-size:15px;margin-top:8px;">
                Your intelligent AI workspace
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _, center, _ = st.columns([1, 1.2, 1])

    with center:

        tab_login, tab_signup = st.tabs(
            ["Log in", "Create account"]
        )

        # =================================================
        # LOGIN
        # =================================================

        with tab_login:

            with st.form("ani_login_form"):

                email = st.text_input(
                    "Email address",
                    key="ani_login_email",
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    key="ani_login_password",
                )

                login_submitted = st.form_submit_button(
                    "Log in",
                    use_container_width=True,
                )

            if login_submitted:

                if not email.strip() or not password:
                    st.warning(
                        "Enter your email and password."
                    )

                else:
                    try:
                        response = client.auth.sign_in_with_password({
                            "email": email.strip(),
                            "password": password,
                        })

                        if response.session and response.user:

                            cookie_saved = store_session(
                                response.session,
                                response.user,
                            )

                            if not cookie_saved:
                                st.warning(
                                    "Login succeeded, but browser "
                                    "session saving failed. "
                                    "Refresh persistence is not confirmed."
                                )

                            return client, response.user.id

                        st.error(
                            "Login did not return an authenticated session."
                        )

                    except Exception as error:
                        st.error(
                            f"Login failed: {str(error)}"
                        )

        # =================================================
        # SIGNUP
        # =================================================

        with tab_signup:

            with st.form("ani_signup_form"):

                name = st.text_input(
                    "Your name",
                    key="ani_signup_name",
                )

                email = st.text_input(
                    "Email address",
                    key="ani_signup_email",
                )

                password = st.text_input(
                    "Create password",
                    type="password",
                    key="ani_signup_password",
                )

                confirm = st.text_input(
                    "Confirm password",
                    type="password",
                    key="ani_signup_confirm",
                )

                signup_submitted = st.form_submit_button(
                    "Create account",
                    use_container_width=True,
                )

            if signup_submitted:

                if not name.strip() or not email.strip():
                    st.warning("Complete all fields.")

                elif len(password) < 8:
                    st.warning(
                        "Password must contain at least 8 characters."
                    )

                elif password != confirm:
                    st.warning("Passwords do not match.")

                else:
                    try:
                        response = client.auth.sign_up({
                            "email": email.strip(),
                            "password": password,
                            "options": {
                                "data": {
                                    "full_name": name.strip()
                                }
                            },
                        })

                        if response.session and response.user:

                            cookie_saved = store_session(
                                response.session,
                                response.user,
                            )

                            if not cookie_saved:
                                st.warning(
                                    "Account created, but browser "
                                    "session saving failed."
                                )

                            return client, response.user.id

                        st.info(
                            "Account created, but no active session "
                            "was returned. Check Supabase email "
                            "confirmation settings, then log in."
                        )

                    except Exception as error:
                        st.error(
                            f"Signup failed: {str(error)}"
                        )

    return None


# =========================================================
# AUTHENTICATION GATE
# =========================================================

def render_auth_gate():

    client = get_supabase_client()

    user_id = st.session_state.get(
        "supabase_user_id"
    )

    # Validate an existing or restored session.
    if user_id:

        try:
            response = client.auth.get_user()
            user = response.user

            if user and user.id == user_id:

                st.session_state["supabase_user_id"] = user.id
                st.session_state["supabase_email"] = user.email

                return client, user.id

        except Exception:
            clear_session_state()
            clear_auth_cookies()

            url = get_setting("SUPABASE_URL")
            key = get_setting("SUPABASE_KEY")

            client = create_client(url, key)
            st.session_state["supabase_client"] = client

    # Show login/signup only when no valid session exists.
    return render_login_page(client)
