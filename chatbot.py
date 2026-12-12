
import json
import uuid
import logging
import inspect
import re

from datetime import datetime
from zoneinfo import ZoneInfo
from types import SimpleNamespace

from groq import Groq

from config import GROQ_API_KEY, MODEL
from tools import TOOLS, AVAILABLE_FUNCTIONS


# =========================================================
# LOGGING AND CLIENT
# =========================================================

logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger(__name__)

client = Groq(
    api_key=GROQ_API_KEY,
    max_retries=0,
    timeout=60.0
)


# =========================================================
# ANI SYSTEM PROMPT
# =========================================================

ANI_SYSTEM_PROMPT = """
You are ANI ✦, a friendly, intelligent, and helpful AI assistant.

PERSONALITY:
- Talk naturally, warmly, and clearly.
- Be friendly without sounding robotic.
- Give direct and accurate answers.
- Explain complicated topics in simple language.
- Use examples when helpful.
- Do not unnecessarily repeat the user's question.

CAPABILITIES:
- General conversation and knowledge.
- Mathematics and calculations using the calculator tool.
- Current date and time using the datetime tool.
- Answer questions about documents when document context is provided.

IMPORTANT:
- Never claim you checked the live web.
- Never invent the current date or time.
- Use tool results when tools are provided.
- If document context is provided, use it to answer the user's question.
- If you do not know something, be honest.
- Do not mention internal tools unless necessary.

RESPONSE STYLE:
- Keep simple answers concise.
- Use headings and bullet points when useful.
- Give complete code when requested.
- Explain errors clearly and suggest practical solutions.
"""


# =========================================================
# ONLY ALLOW ANI TOOLS
# =========================================================

ALLOWED_TOOL_NAMES = {
    "calculator",
    "get_current_datetime"
}

ANI_TOOLS = [
    tool for tool in TOOLS
    if tool.get("function", {}).get("name") in ALLOWED_TOOL_NAMES
]

AVAILABLE_ANI_TOOLS = {
    name: function
    for name, function in AVAILABLE_FUNCTIONS.items()
    if name in ALLOWED_TOOL_NAMES
}


# =========================================================
# INDIA DATETIME
# =========================================================

def get_current_datetime():
    """Return current date and time in India Standard Time."""

    now = datetime.now(ZoneInfo("Asia/Kolkata"))

    return {
        "date": now.strftime("%A, %d %B %Y"),
        "time": now.strftime("%I:%M:%S %p"),
        "day": now.strftime("%A"),
        "timezone": "India Standard Time",
        "timezone_abbreviation": "IST",
        "utc_offset": "+05:30"
    }


# Ensure datetime tool always uses IST.
AVAILABLE_ANI_TOOLS["get_current_datetime"] = get_current_datetime


# =========================================================
# TOOL DETECTION
# =========================================================

TIME_PATTERNS = [
    r"\bwhat time is it\b",
    r"\bwhat is the time\b",
    r"\bwhats the time\b",
    r"\bwhat is the current time\b",
    r"\bwhats the current time\b",
    r"\bcurrent time\b",
    r"\btime right now\b",
    r"\btime now\b",
    r"\btell me the time\b",
    r"\bshow me the time\b",
    r"\bwhat today s time\b",
    r"\bwhat is today s time\b",
    r"\btodays time\b",
    r"\btime in india\b",
]

DATE_PATTERNS = [
    r"\bwhat is today s date\b",
    r"\bwhats today s date\b",
    r"\btoday s date\b",
    r"\bcurrent date\b",
    r"\bdate today\b",
    r"\bwhat date is it\b",
    r"\bwhat day is it\b",
    r"\bwhich day is today\b",
    r"\btodays day\b",
]


CALCULATION_PATTERNS = [
    "calculate",
    "compute",
    "solve",
    "evaluate",
    "what is the result",
    "calculate this",
    "do the math",
    "percentage of",
    "square root",
    "multiply",
    "divide",
    "subtract",
    "add "
]


def normalize_text(text):
    """Normalize text for reliable intent detection."""

    text = str(text).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()


def get_latest_user_message(history):
    """Get the latest user message."""

    for message in reversed(history):

        if message.get("role") == "user":

            content = message.get("content", "")

            if isinstance(content, str):
                return content.strip()

            return ""

    return ""


def is_time_request(text):
    """
    Detect explicit date/time questions only.

    Avoid broad patterns that incorrectly classify
    ordinary conversations as time requests.
    """

    normalized = normalize_text(text)

    patterns = TIME_PATTERNS + DATE_PATTERNS

    return any(
        re.search(pattern, normalized)
        for pattern in patterns
    )


def needs_tools(history):
    """Determine whether the latest message needs a tool."""

    latest_message = get_latest_user_message(history)

    if not latest_message:
        return False

    normalized = normalize_text(latest_message)

    if is_time_request(latest_message):
        return True

    if any(
        normalize_text(pattern) in normalized
        for pattern in CALCULATION_PATTERNS
    ):
        return True

    has_numbers = bool(
        re.search(r"\d", latest_message)
    )

    has_operator = bool(
        re.search(r"[\+\*/%]|\d\s*-\s*\d", latest_message)
    )

    return has_numbers and has_operator


def get_request_tools(history):
    """Provide tools only when needed."""

    if needs_tools(history):
        return ANI_TOOLS

    return None


# =========================================================
# MESSAGE BUILDER
# =========================================================

def build_messages(history):

    messages = [
        {
            "role": "system",
            "content": ANI_SYSTEM_PROMPT
        }
    ]

    for message in history:

        role = message.get("role")

        if role not in ("user", "assistant"):
            continue

        content = message.get("content", "")

        if content is None:
            continue

        messages.append({
            "role": role,
            "content": str(content)
        })

    return messages


# =========================================================
# TOOL EVENT CALLBACK
# =========================================================

def notify_tool_event(callback, event):

    if callback is None:
        return

    try:
        callback(event)

    except Exception:
        logger.exception("Tool event callback failed")


# =========================================================
# DIRECT DATETIME RESPONSE
# =========================================================

def generate_time_response(tool_callback=None):
    """Generate an accurate India time response."""

    notify_tool_event(
        tool_callback,
        {
            "type": "tool_start",
            "tool": "get_current_datetime"
        }
    )

    result = get_current_datetime()

    notify_tool_event(
        tool_callback,
        {
            "type": "tool_end",
            "tool": "get_current_datetime",
            "result": result
        }
    )

    return (
        f"It's currently **{result['time']} IST** "
        f"on **{result['date']}**."
    )


# =========================================================
# TOOL EXECUTION
# =========================================================

def execute_tool(tool_name, arguments):
    """Execute only tools allowed for ANI."""

    if tool_name not in AVAILABLE_ANI_TOOLS:
        return {
            "error": "This tool is not available in ANI."
        }

    function = AVAILABLE_ANI_TOOLS[tool_name]

    try:

        if isinstance(arguments, str):
            arguments = json.loads(arguments)

        if not isinstance(arguments, dict):
            arguments = {}

        result = function(**arguments)

        if inspect.isawaitable(result):
            return {
                "error": "Asynchronous tools are not supported."
            }

        if isinstance(result, (dict, list)):
            return result

        return str(result)

    except Exception as error:

        logger.exception(
            "Tool execution failed: %s",
            tool_name
        )

        return {
            "error": f"Unable to execute {tool_name}: {str(error)}"
        }


# =========================================================
# TOOL CALL PROCESSING
# =========================================================

def process_tool_calls(
    response_message,
    messages,
    tool_callback=None
):
    """Execute model-requested tool calls."""

    tool_calls = (
        getattr(response_message, "tool_calls", None) or []
    )

    messages.append({
        "role": "assistant",
        "content": response_message.content or "",
        "tool_calls": [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.function.name,
                    "arguments": call.function.arguments
                }
            }
            for call in tool_calls
        ]
    })

    for call in tool_calls:

        tool_name = call.function.name
        arguments = call.function.arguments

        notify_tool_event(
            tool_callback,
            {
                "type": "tool_start",
                "tool": tool_name
            }
        )

        result = execute_tool(
            tool_name,
            arguments
        )

        messages.append({
            "role": "tool",
            "tool_call_id": call.id,
            "content": json.dumps(
                result,
                ensure_ascii=False,
                default=str
            )
        })

        notify_tool_event(
            tool_callback,
            {
                "type": "tool_end",
                "tool": tool_name,
                "result": result
            }
        )

    return messages


# =========================================================
# ERROR HANDLING
# =========================================================

def friendly_error(error):

    error_text = str(error).lower()

    if "429" in error_text or "rate_limit" in error_text:
        return (
            "ANI is temporarily receiving too many requests. "
            "Please wait a moment and try again."
        )

    if "401" in error_text or "authentication" in error_text:
        return (
            "ANI could not authenticate with the AI service. "
            "Please check the API configuration."
        )

    if "timeout" in error_text:
        return (
            "The response took too long. "
            "Please try again."
        )

    logger.error("ANI generation error: %s", error)

    return (
        "Something went wrong while generating the response. "
        "Please try again."
    )


# =========================================================
# STREAMING RESPONSE
# =========================================================

def generate_streaming_response(
    history,
    temperature=0.7,
    max_tokens=1024,
    tool_callback=None,
    **kwargs
):
    """Generate streaming responses for ANI."""

    latest_message = get_latest_user_message(history)

    # Explicit date/time requests only.
    if is_time_request(latest_message):

        try:
            yield generate_time_response(tool_callback)

        except Exception as error:
            logger.exception("Datetime response failed")
            yield friendly_error(error)

        return

    messages = build_messages(history)
    request_tools = get_request_tools(history)

    collected_content = []

    try:

        for iteration in range(2):

            request_args = {
                "model": MODEL,
                "messages": messages,
                "temperature": temperature,
                "max_completion_tokens": max_tokens,
                "stream": True
            }

            if request_tools:
                request_args["tools"] = request_tools
                request_args["tool_choice"] = "auto"

            stream = client.chat.completions.create(
                **request_args
            )

            collected_content = []
            collected_tool_calls = {}

            for chunk in stream:

                if not chunk.choices:
                    continue

                delta = chunk.choices[0].delta

                if delta.content:
                    collected_content.append(delta.content)
                    yield delta.content

                if delta.tool_calls:

                    for tool_delta in delta.tool_calls:

                        index = tool_delta.index

                        if index not in collected_tool_calls:
                            collected_tool_calls[index] = {
                                "id": "",
                                "name": "",
                                "arguments": ""
                            }

                        current = collected_tool_calls[index]

                        if tool_delta.id:
                            current["id"] += tool_delta.id

                        if tool_delta.function:

                            if tool_delta.function.name:
                                current["name"] += (
                                    tool_delta.function.name
                                )

                            if tool_delta.function.arguments:
                                current["arguments"] += (
                                    tool_delta.function.arguments
                                )

            if not collected_tool_calls:
                return

            tool_call_objects = []

            for index in sorted(collected_tool_calls):

                item = collected_tool_calls[index]

                tool_call_objects.append(
                    SimpleNamespace(
                        id=item["id"],
                        type="function",
                        function=SimpleNamespace(
                            name=item["name"],
                            arguments=item["arguments"]
                        )
                    )
                )

            response_message = SimpleNamespace(
                content="".join(collected_content) or None,
                tool_calls=tool_call_objects
            )

            messages = process_tool_calls(
                response_message,
                messages,
                tool_callback
            )

        yield "I couldn't complete that request. Please try again."

    except Exception as error:

        logger.exception(
            "ANI streaming response failed"
        )

        if not collected_content:
            yield friendly_error(error)


# =========================================================
# NON-STREAMING RESPONSE
# =========================================================

def generate_agent_response(
    history,
    temperature=0.7,
    max_tokens=1024,
    tool_callback=None,
    **kwargs
):
    """Generate a complete non-streaming response."""

    latest_message = get_latest_user_message(history)

    if is_time_request(latest_message):

        try:
            return generate_time_response(tool_callback)

        except Exception as error:
            logger.exception("Datetime response failed")
            return friendly_error(error)

    messages = build_messages(history)
    request_tools = get_request_tools(history)

    try:

        for iteration in range(2):

            request_args = {
                "model": MODEL,
                "messages": messages,
                "temperature": temperature,
                "max_completion_tokens": max_tokens
            }

            if request_tools:
                request_args["tools"] = request_tools
                request_args["tool_choice"] = "auto"

            response = client.chat.completions.create(
                **request_args
            )

            response_message = response.choices[0].message

            if not response_message.tool_calls:
                return response_message.content or ""

            messages = process_tool_calls(
                response_message,
                messages,
                tool_callback
            )

        return (
            "I couldn't complete that request. "
            "Please try again."
        )

    except Exception as error:

        logger.exception("ANI response failed")
        return friendly_error(error)


# =========================================================
# COMPATIBILITY FUNCTION
# =========================================================

def generate_response(
    history,
    temperature=0.7,
    max_tokens=1024,
    **kwargs
):
    return generate_agent_response(
        history,
        temperature=temperature,
        max_tokens=max_tokens,
        **kwargs
    )


# =========================================================
# TERMINAL TEST
# =========================================================

if __name__ == "__main__":

    test_messages = [
        "Hii, how are you?",
        "Tell me a joke",
        "What today's time",
        "What time is it?",
        "What is today's date?",
        "Calculate 125*48+250"
    ]

    print("\nANI ✦ Intent Detection Tests\n")

    for message in test_messages:
        print(
            f"{message} -> "
            f"{is_time_request(message)}"
        )

    print("\nANI ✦ Current Time Test\n")

    test_history = [
        {
            "role": "user",
            "content": "What today's time"
        }
    ]

    print(
        generate_time_response()
    )
