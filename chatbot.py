
import json
import uuid
import logging
import inspect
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
You are ANI, a friendly, intelligent, and helpful AI assistant.

Personality:
- Talk naturally, warmly, and clearly.
- Be friendly without sounding robotic.
- Give direct answers.
- Explain complicated topics in simple language.
- Use examples when helpful.
- Do not unnecessarily repeat the user's question.

Capabilities:
- General conversation and knowledge.
- Mathematics and calculations using the calculator tool.
- Current date and time using the datetime tool.
- Answer questions about documents when document context is provided.

Important:
- Never claim you checked the live web.
- Do not invent current date or time.
- When a current date or time is requested, use the datetime tool.
- If document context is provided, use it to answer the user's question.
- If you do not know something, be honest.
- Do not mention internal tools unless necessary.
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
# TOOL DETECTION
# =========================================================

TIME_PATTERNS = [
    "what time",
    "what is the time",
    "what's the time",
    "what is today's time",
    "what today time",
    "today time",
    "time today",
    "current time",
    "time now",
    "tell me the time",
    "show me the time",
    "what is the current time",
    "what's the current time",
    "date today",
    "today date",
    "what date",
    "what is today's date",
    "what's today's date",
    "current date",
    "today's date",
    "what day is it",
    "what is today",
    "which day is today",
    "today's day"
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


def needs_tools(history):
    """Detect whether the latest user message needs a tool."""

    latest_message = ""

    for message in reversed(history):
        if message.get("role") == "user":
            latest_message = str(message.get("content", "")).strip()
            break

    if not latest_message:
        return False

    text = latest_message.lower()

    # Date and time detection
    if any(pattern in text for pattern in TIME_PATTERNS):
        return True

    # Explicit calculation requests
    if any(pattern in text for pattern in CALCULATION_PATTERNS):
        return True

    # Arithmetic expressions containing numbers and operators
    import re

    has_numbers = bool(re.search(r"\d", text))
    has_operator = bool(
        re.search(r"[\+\*/%]|\d\s*-\s*\d", text)
    )

    if has_numbers and has_operator:
        return True

    return False


def get_request_tools(history):
    """Only provide tools when the user request needs them."""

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
        logger.exception("Tool execution failed: %s", tool_name)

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
    """Execute model-requested tool calls and append results."""

    tool_calls = getattr(response_message, "tool_calls", None) or []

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

        result = execute_tool(tool_name, arguments)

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
        return "ANI could not authenticate with the AI service. Please check the API configuration."

    if "timeout" in error_text:
        return "The response took too long. Please try again."

    return "Something went wrong while generating the response. Please try again."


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
    """
    Generate a streaming response.
    Tool calls are enabled only when required.
    """

    messages = build_messages(history)
    request_tools = get_request_tools(history)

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
                                current["name"] += tool_delta.function.name

                            if tool_delta.function.arguments:
                                current["arguments"] += tool_delta.function.arguments

            # No tool calls: generation is complete
            if not collected_tool_calls:
                return

            # Convert streamed tool calls into compatible objects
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

            # Next iteration gets the tool result and produces the answer.

        return

    except Exception as error:
        logger.exception("ANI streaming response failed")

        # Avoid adding an error message after partial streamed output.
        if not collected_content if "collected_content" in locals() else True:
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
    """Generate a complete response without streaming."""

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

        return "I couldn't complete that request. Please try again."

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
    test_history = [
        {
            "role": "user",
            "content": "what today time"
        }
    ]

    print("ANI:", end=" ", flush=True)

    for part in generate_streaming_response(test_history):
        print(part, end="", flush=True)

    print()
