
"""Supabase chat storage for ANI ✦."""

from datetime import datetime, timezone


def create_conversation(client, user_id, title="New Chat"):
    result = client.table("conversations").insert({
        "user_id": user_id,
        "title": title,
    }).execute()
    return result.data[0]["id"]


def list_conversations(client, user_id):
    result = (
        client.table("conversations")
        .select("id,title,created_at,updated_at")
        .eq("user_id", user_id)
        .order("updated_at", desc=True)
        .execute()
    )
    return result.data or []


def load_messages(client, user_id, conversation_id):
    result = (
        client.table("messages")
        .select("role,content")
        .eq("user_id", user_id)
        .eq("conversation_id", conversation_id)
        .order("created_at")
        .execute()
    )
    return result.data or []


def save_message(client, user_id, role, content, conversation_id):
    client.table("messages").insert({
        "user_id": user_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
    }).execute()

    updates = {
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

    if role == "user":
        result = (
            client.table("conversations")
            .select("title")
            .eq("id", conversation_id)
            .eq("user_id", user_id)
            .maybe_single()
            .execute()
        )

        if result.data and result.data.get("title") == "New Chat":
            updates["title"] = content[:40]

    (
        client.table("conversations")
        .update(updates)
        .eq("id", conversation_id)
        .eq("user_id", user_id)
        .execute()
    )


def clear_conversation(client, user_id, conversation_id):
    (
        client.table("messages")
        .delete()
        .eq("user_id", user_id)
        .eq("conversation_id", conversation_id)
        .execute()
    )


def delete_all_history(client, user_id):
    (
        client.table("conversations")
        .delete()
        .eq("user_id", user_id)
        .execute()
    )


def rename_conversation(client, user_id, conversation_id, title):
    (
        client.table("conversations")
        .update({
            "title": title.strip()[:60],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        .eq("id", conversation_id)
        .eq("user_id", user_id)
        .execute()
    )
