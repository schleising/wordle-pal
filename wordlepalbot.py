import json
import re
import sys
from typing import Any
from datetime import date
import logging
from pathlib import Path
from urllib.parse import urlencode, urlparse
import warnings

import aiohttp

from dateparser import parse

from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackContext

from bs4 import BeautifulSoup

from simple_openai import AsyncSimpleOpenai
from simple_openai.models import open_ai_models

from WordList.WordList import Words
from wordlepal import RunGame, GenerateDistGraphic

FOOTBALL_API_BASE_URL = "https://www.schleising.net"
FOOTBALL_API_HISTORY_QUERY_URL = "/football/api/history/query/"
SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"

VALID_CHAT_IDS = [
    -709419375, # Test chat
    -417681459, # Tim and Dean
]

# Define the storage path
storage_path = Path("/storage")

# File containing the last dalle request per user
last_dalle_request_file = storage_path / "last_dalle_request.json"

# Load the last dalle request per user
if last_dalle_request_file.exists():
    with open(last_dalle_request_file, "r") as file:
        last_dalle_requests = json.load(file)
        print(f"Loaded last dalle requests: {last_dalle_requests}")
else:
    last_dalle_requests: dict[str, str] = {}
    print("No last dalle requests found")


# Function to check that the request comes from a valid chat
def is_valid_chat(update: Update) -> bool:
    # Check the chat ID is in the list of valid chat IDs
    if update.message is not None and update.message.chat_id in VALID_CHAT_IDS:
        print(f"Valid chat ID: {update.message.chat_id}")
        return True
    else:
        print(f"Invalid chat ID: {update.message.chat_id if update.message else 'No message'}")
        return False

# Define a handler for /guess
async def guess(update: Update, context):
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # First check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        # Print the date and user to the log
        print(
            f"{date.today()} Instigated by {update.message.from_user.first_name} {update.message.from_user.last_name} in chat {update.message.chat.title}"
        )

        # Get the requested date
        commands: list[str] = update.message.text.split(" ")

        # Get the requested date if it exists in the command (only accessible by me)
        if len(commands) > 1:
            wordDate = parse(" ".join(commands[1:]), settings={"DATE_ORDER": "DMY"})

            if wordDate is None:
                # If the date couldn't be parsed, let the user know and return
                await update.message.reply_text(" ".join(commands[1:]))
                return
            else:
                # If the date was parsed, set it as the word date
                wordDate = wordDate.date()

            if (
                update.message.from_user.first_name != "Stephen"
                or update.message.from_user.last_name != "Schleising"
            ):
                if wordDate > date.today():
                    print(f"Future date requested: {wordDate}")
                    await update.message.reply_text(
                        f"Sorry {update.message.from_user.first_name}, no peeking into the future for you"
                    )
                    return
        else:
            # If no date is given use today's date
            wordDate = date.today()

        # Guess the word returning the day number and guess history for the response
        words = Words()
        words.GuessWord(wordDate=wordDate)

        # If the date is in bounds
        if not words.dateOutOfBounds:
            # Join the guess history lines into strings
            guessStrings = [
                "".join(guessGraphic) for guessGraphic in words.guessHistory
            ]

            # Create a list for the output text
            msgLines: list[str] = []

            # Add the first line of text which shows how many guesses it took
            msgLines.append(f"Wordle {words.dayNumber} {words.guessNumberString}/6")

            # Add a blank line
            msgLines.append("")

            # Add the guess history strings
            msgLines.extend(guessStrings)

            # Send the reply removing the quote of the original /guess message
            await update.message.reply_text("\n".join(msgLines), do_quote=False)
        else:
            # State that the words have all been used up
            await update.message.reply_text("It's all over, all the words have gone...")


async def RunGameHandler(context: CallbackContext) -> None:
    # Run the game once a day to update the stats
    RunGame(wordDate=date.today(), downloadWords=True, writeFiles=True, verbose=True)


async def dist(update: Update, context):
    # Generate the image and return it without a quote
    with open(GenerateDistGraphic(), "rb") as imageFile:
        if update.message is not None:
            # Check the request comes from a valid chat
            if not is_valid_chat(update):
                await update.message.reply_text(
                    "Sorry, this command is not available in this chat", do_quote=False
                )
                return

            await update.message.reply_photo(imageFile, do_quote=False)


async def image(update: Update, context):
    # Check all the required data is available
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        await update.message.reply_text(
            f"Sorry {update.message.from_user.first_name}, this feature has been disabled for now.",
            do_quote=False,
        )


async def gpt(update: Update, context):
    # Check all the required data is available
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        # Send a typing action to the user
        await update.get_bot().send_chat_action(update.message.chat.id, "typing")

        # Get the request from the message
        input_text = " ".join(update.message.text.split(" ")[1:])

        # Set the name to the user's name
        name = update.message.from_user.first_name

        # Log the request
        print(
            f"{date.today()} GPT Instigated by {update.message.from_user.first_name} {update.message.from_user.last_name} in chat {update.message.chat.title}"
        )
        print(f"Request: {input_text}")

        # Send the request to the OpenAI API
        response = await simple_openai_client.get_chat_response(
            input_text,
            name,
            str(update.message.chat.id),
            max_tool_calls=2,
            add_date_time=True,
        )

        # Check the response is valid
        if response.success:
            # Log the response
            print(f"Response: {response.message}")

            # Split into chunks of 3072 characters or less, breaking at newlines to avoid cutting sentences in half
            chunks = []
            message = response.message
            while len(message) > 0:
                if len(message) <= 3072:
                    chunks.append(message)
                    break
                else:
                    # Find the last newline before the 3072 character limit
                    split_index = message.rfind("\n", 0, 3072)

                    if split_index == -1:
                        # If there is no newline, split at the last space
                        split_index = message.rfind(" ", 0, 3072)

                        if split_index == -1:
                            # If there is no space, split at 3072 characters
                            split_index = 3072

                    # Add the chunk to the list
                    chunks.append(message[:split_index])

                    # Remove the chunk from the message
                    message = message[split_index:].lstrip()

            # Send the response to the user
            first_chunk = True
            use_markdown = True

            for chunk in chunks:
                # Send each chunk, quoting only the first one.
                # If Telegram rejects Markdown entities, fall back to plain text.
                try:
                    if use_markdown:
                        await update.message.reply_text(
                            chunk,
                            do_quote=first_chunk,
                            parse_mode=ParseMode.MARKDOWN,
                        )
                    else:
                        await update.message.reply_text(chunk, do_quote=first_chunk)
                except BadRequest as exc:
                    if use_markdown and "Can't parse entities" in str(exc):
                        print(
                            "Telegram markdown parse failed, retrying as plain text"
                        )
                        await update.message.reply_text(chunk, do_quote=first_chunk)
                        use_markdown = False
                    else:
                        raise

                # Set first_chunk to False after the first iteration
                first_chunk = False

        else:
            # Log the error
            print(f"Error: {response.message}")

            # If the response is invalid, let the user know
            await update.message.reply_text(
                f"There was a problem...\n\n{response.message}", do_quote=False
            )


async def dalle(update: Update, context):
    # Check all the required data is available
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        await update.message.reply_text(
            f"Sorry {update.message.from_user.first_name}, this feature has been disabled for now.",
            do_quote=False,
        )


async def remix(update: Update, context):
    # Check all the required data is available
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        # Send an upload photo action to the user
        await update.get_bot().send_chat_action(update.message.chat.id, "upload_photo")

        # Get the request from the message
        input_text = last_dalle_requests.get(
            f"{update.message.from_user.id}-{update.message.chat_id}", "A creepy cat"
        )

        # Log the request
        print(
            f"{date.today()} DALL-E Remix Instigated by {update.message.from_user.first_name} {update.message.from_user.last_name} in chat {update.message.chat.title}"
        )
        print(f"Request: {input_text}")
        print(f"User ID: {update.message.from_user.id}")

        # Send a message to the user to let them know the image is being generated
        await update.message.reply_text(
            f"OK {update.message.from_user.first_name}, using DALL-E to remix your image of {input_text}\n\nPlease do be patient...",
            do_quote=False,
        )

        # Send the request to the OpenAI API
        response = await simple_openai_client.get_image_url(input_text)

        # Check the response is valid
        if response.success:
            # Log the response
            print(f"Response: {response.message}")

            # Send the image to the user
            await update.message.reply_photo(response.message, do_quote=True)
        else:
            # If the response is not OK, log the error
            print(f"Error: {response.message}")

            # Send a message to the user to let them know the image could not be generated
            await update.message.reply_text(
                f"Sorry {update.message.from_user.first_name}, I could not generate your image of {input_text}\n\n{response.message}",
                do_quote=False,
            )


async def visualise(update: Update, context):
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        # Send an upload photo action to the user
        await update.get_bot().send_chat_action(update.message.chat.id, "upload_photo")

        # Get the chat history
        chat_history = simple_openai_client.get_truncated_chat_history(
            str(update.message.chat.id)
        )

        # Log the request
        print(
            f"{date.today()} DALL-E Visualisation Instigated by {update.message.from_user.first_name} {update.message.from_user.last_name} in chat {update.message.chat.title}"
        )
        print(f"Request: {chat_history}")

        # Send a message to the user to let them know the image is being generated
        await update.message.reply_text(
            f"OK {update.message.from_user.first_name}, using DALL-E to generate your visualisation of the chat history\n\nPlease do be patient...",
            do_quote=False,
        )

        # Send the request to the OpenAI API
        response = await simple_openai_client.get_image_url(chat_history)

        # Check the response is valid
        if response.success:
            # Log the response
            print(f"Response: {response.message}")

            # Send the image to the user
            await update.message.reply_photo(response.message, do_quote=True)
        else:
            # If the response is not OK, log the error
            print(f"Error: {response.message}")

            if "too long" in response.message:
                reason = "because the chat history is too long"
            else:
                reason = response.message

            # Send a message to the user to let them know the image could not be generated
            await update.message.reply_text(
                f"Sorry {update.message.from_user.first_name}, I could not generate your visualisation of the chat history {reason}\n\n",
                do_quote=False,
            )


async def clear_chat(update: Update, context):
    if (
        update.message is not None
        and update.message.from_user is not None
        and update.message.text is not None
    ):
        # Check the request comes from a valid chat
        if not is_valid_chat(update):
            await update.message.reply_text(
                "Sorry, this command is not available in this chat", do_quote=False
            )
            return

        print("Clearing chat history...")
        # Send an upload photo action to the user
        simple_openai_client.clear_chat(str(update.message.chat.id))
    else:
        print("No message found to clear chat history")


async def query_football(request: dict[str, Any]) -> str:
    """Queries football data using the Football API."""
    print("Querying football data...")

    def pretty_log_json(content: str, prefix: str) -> None:
        try:
            formatted = json.dumps(json.loads(content), indent=2, ensure_ascii=True)
            print(f"{prefix}\n{formatted}\n")
        except json.JSONDecodeError:
            print(f"{prefix}\n{content}\n")

    if not isinstance(request, dict):
        content = json.dumps(
            {
                "ok": False,
                "error": "request must be an object",
            },
            ensure_ascii=True,
        )
        pretty_log_json(content, "Football query validation failed")
        return content

    print(f"URL: {FOOTBALL_API_BASE_URL}{FOOTBALL_API_HISTORY_QUERY_URL}")
    pretty_log_json(
        json.dumps({"request": request}, ensure_ascii=True),
        "Football query request",
    )

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {football_api_key}",
    }

    timeout = aiohttp.ClientTimeout(total=30)

    try:
        async with aiohttp.ClientSession(
            headers=headers,
            base_url=FOOTBALL_API_BASE_URL,
            timeout=timeout,
        ) as session:
            async with session.post(
                FOOTBALL_API_HISTORY_QUERY_URL,
                json={"request": request},
            ) as response:
                if response.status == 200:
                    try:
                        response_json = await response.json(content_type=None)
                        content = json.dumps(response_json, ensure_ascii=True)
                    except (ValueError, json.JSONDecodeError):
                        content = json.dumps(
                            {
                                "ok": True,
                                "raw_response": await response.text(),
                            },
                            ensure_ascii=True,
                        )

                    print("Got football response")
                    pretty_log_json(content, "Football query response")
                else:
                    error_message = f"HTTP {response.status}"

                    try:
                        error_payload = await response.json(content_type=None)
                        if isinstance(error_payload, dict):
                            api_message = str(error_payload.get("error", "")).strip()
                            if api_message:
                                error_message = f"HTTP {response.status}: {api_message}"
                    except (ValueError, json.JSONDecodeError):
                        raw_error = (await response.text()).strip()
                        if raw_error:
                            error_message = (
                                f"HTTP {response.status}: {raw_error[:400]}"
                            )

                    content = json.dumps(
                        {
                            "ok": False,
                            "error": error_message,
                        },
                        ensure_ascii=True,
                    )

                    print(f"Football API returned an error: {error_message}")
                    pretty_log_json(content, "Football query error response")
    except aiohttp.ClientError as exc:
        content = json.dumps(
            {
                "ok": False,
                "error": f"failed to fetch football data ({exc})",
            },
            ensure_ascii=True,
        )
        pretty_log_json(content, "Football query request failed")
    except ValueError as exc:
        content = json.dumps(
            {
                "ok": False,
                "error": f"unexpected football data response format ({exc})",
            },
            ensure_ascii=True,
        )
        pretty_log_json(content, "Football query parsing failed")

    return content


async def search(query: str) -> str:
    """Searches the internet for information"""
    print(f"Searching for {query}...")

    def compact_text(value: str, limit: int = 280) -> str:
        clean = re.sub(r"\s+", " ", value).strip()
        if len(clean) <= limit:
            return clean
        return f"{clean[: limit - 3].rstrip()}..."

    def pretty_log_json(content: str, prefix: str) -> None:
        try:
            formatted = json.dumps(json.loads(content), indent=2, ensure_ascii=True)
            print(f"{prefix}\n{formatted}\n")
        except json.JSONDecodeError:
            print(f"{prefix}\n{content}\n")

    clean_query = query.strip()
    if not clean_query:
        return json.dumps(
            {
                "ok": False,
                "query": "",
                "error": "empty search query",
                "results": [],
            },
            ensure_ascii=True,
        )

    request_params = {
        "api_key": serpapi_api_key,
        "engine": "google",
        "google_domain": "google.co.uk",
        "q": clean_query,
        "hl": "en",
        "gl": "gb",
        "location": "United Kingdom",
        "lr": "lang_en",
        "num": "10",
    }

    # Print a redacted URL that matches the real request params.
    redacted_params = dict(request_params)
    redacted_params["api_key"] = "[redacted]"
    print(f"URL: {SERPAPI_SEARCH_URL}?{urlencode(redacted_params)}")

    # Set the headers
    headers = {
        "Content-Type": "application/json",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/133.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
        "Accept-Language": "en-GB,en;q=0.9",
    }

    timeout = aiohttp.ClientTimeout(total=20)

    def source_priority(link: str) -> int:
        hostname = urlparse(link).netloc.lower()
        if "bbc." in hostname:
            return 2
        if "theguardian.com" in hostname or "guardian.co.uk" in hostname:
            return 1
        return 0

    # Open a session
    try:
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            # Send the request
            async with session.get(SERPAPI_SEARCH_URL, params=request_params) as response:
                # Check the status code
                if response.status == 200:
                    # Get the response content
                    response_json = await response.json(content_type=None)

                    # SerpApi can return error payloads with HTTP 200.
                    if isinstance(response_json, dict) and response_json.get("error"):
                        content = json.dumps(
                            {
                                "ok": False,
                                "query": clean_query,
                                "error": str(response_json.get("error", "unknown SerpApi error")),
                                "results": [],
                            },
                            ensure_ascii=True,
                        )
                        pretty_log_json(content, "SerpApi returned an error")
                        return content

                    # Collect result candidates from multiple SerpApi sections.
                    organic_results = response_json.get("organic_results", [])
                    news_results = response_json.get("news_results", [])
                    items = organic_results + news_results

                    # Filter and score results.
                    filtered_items = []
                    seen_links: set[str] = set()
                    for item in items:
                        link = item.get("link", "").strip()
                        title = compact_text(item.get("title", ""), limit=180)
                        snippet_source = item.get("snippet", "")
                        if not snippet_source:
                            highlights = item.get("snippet_highlighted_words", [])
                            if isinstance(highlights, list):
                                snippet_source = " ".join(str(word) for word in highlights)
                            else:
                                snippet_source = str(highlights)
                        snippet = compact_text(
                            str(snippet_source),
                            limit=320,
                        )

                        if not link.startswith("http"):
                            continue

                        if link.lower().endswith(".pdf"):
                            continue

                        if link in seen_links:
                            continue
                        seen_links.add(link)

                        filtered_items.append(
                            {
                                "link": link,
                                "title": title,
                                "snippet": snippet,
                                "priority": source_priority(link),
                            }
                        )

                    # Prefer BBC/Guardian links while preserving stability for equal scores.
                    ranked_items = sorted(
                        enumerate(filtered_items),
                        key=lambda pair: (-int(pair[1]["priority"]), pair[0]),
                    )

                    # Build deterministic JSON output for tool-call consumption.
                    results = []
                    max_results = 6
                    for idx, (_, item) in enumerate(ranked_items[:max_results], start=1):
                        link_value = str(item["link"])
                        title_value = str(item["title"])
                        snippet_value = str(item["snippet"])

                        hostname = urlparse(link_value).netloc.lower()
                        if "bbc." in hostname:
                            source = "BBC"
                        elif (
                            "theguardian.com" in hostname
                            or "guardian.co.uk" in hostname
                        ):
                            source = "Guardian"
                        else:
                            source = hostname or "Unknown"

                        results.append(
                            {
                                "rank": idx,
                                "source": source,
                                "title": title_value or "No title",
                                "link": link_value,
                                "snippet": snippet_value or "No snippet",
                                "is_preferred_source": source in {"BBC", "Guardian"},
                            }
                        )

                    content = json.dumps(
                        {
                            "ok": True,
                            "query": clean_query,
                            "result_count": len(results),
                            "results": results,
                            "guidance": (
                                "Prefer rank 1 unless another result is clearly more relevant. "
                                "Use get_link with the chosen result link for full page content."
                            )
                        },
                        ensure_ascii=True,
                    )

                    # Print success
                    pretty_log_json(content, "Got search results")
                else:
                    error_message = f"HTTP {response.status}"
                    try:
                        error_payload = await response.json(content_type=None)
                        if isinstance(error_payload, dict):
                            api_message = str(error_payload.get("error", "")).strip()
                            if api_message:
                                error_message = f"HTTP {response.status}: {api_message}"
                    except (ValueError, json.JSONDecodeError):
                        raw_error = (await response.text()).strip()
                        if raw_error:
                            error_message = f"HTTP {response.status}: {raw_error[:400]}"

                    # Return an error
                    content = json.dumps(
                        {
                            "ok": False,
                            "query": clean_query,
                            "error": error_message,
                            "results": [],
                        },
                        ensure_ascii=True,
                    )

                    pretty_log_json(content, "Search API returned an error")
    except aiohttp.ClientError as exc:
        content = json.dumps(
            {
                "ok": False,
                "query": clean_query,
                "error": f"failed to fetch search results ({exc})",
                "results": [],
            },
            ensure_ascii=True,
        )
        pretty_log_json(content, "Search request failed")
    except ValueError as exc:
        content = json.dumps(
            {
                "ok": False,
                "query": clean_query,
                "error": f"unexpected search response format ({exc})",
                "results": [],
            },
            ensure_ascii=True,
        )
        pretty_log_json(content, "Search response parsing failed")

    return content


async def get_link(link: str) -> str:
    """Gets the body of a web page from the link returned by the search"""
    print(f"Getting link {link}...")

    def normalise_whitespace(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    def is_boilerplate(text: str) -> bool:
        lowered = text.lower()
        blocked_phrases = [
            "skip to content",
            "cookie",
            "privacy policy",
            "advertisement",
            "advertising",
            "sign up for",
            "newsletter",
            "follow us",
            "all rights reserved",
            "share this",
        ]
        return any(phrase in lowered for phrase in blocked_phrases)

    def extract_text_from_container(container) -> list[str]:
        lines: list[str] = []
        for node in container.select("h1, h2, h3, p, li, blockquote"):
            text = normalise_whitespace(node.get_text(" ", strip=True))
            if not text or is_boilerplate(text):
                continue
            lines.append(text)
        return lines

    def parse_page_content(html: str, page_url: str) -> str:
        bs = BeautifulSoup(html, "html.parser")

        # Remove common non-content sections before extraction.
        for removable in bs.select(
            "script, style, noscript, svg, nav, footer, header, aside, form, button"
        ):
            removable.decompose()

        hostname = urlparse(page_url).netloc.lower()
        selectors: list[str]

        if "bbc." in hostname:
            selectors = [
                "main#main-content article",
                "main[role='main'] article",
                "article",
                "main#main-content",
            ]
        elif "theguardian.com" in hostname or "guardian.co.uk" in hostname:
            selectors = [
                "div[data-gu-name='body']",
                ".article-body-commercial-selector",
                "main article",
                "article",
            ]
        else:
            selectors = ["article", "main", "[role='main']"]

        extracted_lines: list[str] = []

        for selector in selectors:
            container = bs.select_one(selector)
            if container is None:
                continue
            extracted_lines = extract_text_from_container(container)
            if len(extracted_lines) >= 5:
                break

        if not extracted_lines:
            # Final fallback if we can't find a useful article/main container.
            extracted_lines = extract_text_from_container(bs)

        # De-duplicate while preserving order.
        deduped_lines: list[str] = []
        seen: set[str] = set()
        for line in extracted_lines:
            if line in seen:
                continue
            seen.add(line)
            deduped_lines.append(line)

        return "\n".join(deduped_lines)

    # Set the headers
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/133.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-GB,en;q=0.9",
    }

    # Open a session
    async with aiohttp.ClientSession(headers=headers) as session:
        # Send the request
        async with session.get(link) as response:
            # Check the status code
            if response.status == 200:
                # Get the response content
                response_text = await response.text()

                # Parse and clean the article text.
                content = parse_page_content(response_text, link)

                # Print success
                print(f"Got Content\n{content}\n\n")

            else:
                # Log the error
                print("Error downloading URL")

                # Return the content of the response as the error message
                content = f"Error: {response.status}"

    # Return the content
    return content


# Log errors
async def error(update, context):
    logger.warning('Update "%s" caused error "%s"', update, context.error)


# Main function
def main():
    # Create the Updater and pass it your bot's token.
    # Make sure to set use_context=True to use the new context based callbacks
    # Post version 12 this will no longer be necessary
    try:
        # Get the token from the secret.txt file, this is exclued from git, so may not exist
        with open(Path("secret.txt"), "r", encoding="utf8") as secretFile:
            token = secretFile.read()
    except:
        # If secret.txt is not available, print some help and exit
        print(
            "No secret.txt file found, you need to put your token from BotFather in here"
        )
        sys.exit()

    # Create the application
    application = ApplicationBuilder().token(token).build()

    # On receipt of a /guess command call the guess() function
    application.add_handler(CommandHandler("guess", guess))

    # On receipt of a /dist command call the dist() function
    application.add_handler(CommandHandler("dist", dist))

    # On receipt of a /image command call the image() function
    application.add_handler(CommandHandler("image", image))

    # On receipt of a /gpt command call the gpt() function
    application.add_handler(CommandHandler("gpt", gpt))

    # On receipt of a /got command call the gpt() function to cover the most common typo
    application.add_handler(CommandHandler("got", gpt))

    # On receipt of a /dalle command call the dalle() function
    application.add_handler(CommandHandler("dalle", dalle))

    # On receipt of a /remix command repeat the last dalle request
    application.add_handler(CommandHandler("remix", remix))

    # On receipt of a /visualise command call the visualise() function
    application.add_handler(CommandHandler("visualise", visualise))

    # On receipt of a /vis command call the visualise() function to cover the most common typo
    application.add_handler(CommandHandler("vis", visualise))

    # On receipt of a /clear command call the clear_chat() function to clear the chat history for this chat
    application.add_handler(CommandHandler("clear", clear_chat))

    # Add the error handler to log errors
    application.add_error_handler(error)

    # Start the bot polling
    application.run_polling()


if __name__ == "__main__":
    # Filter out a warning from dateparser
    warnings.filterwarnings(
        "ignore", message="The localize method is no longer necessary"
    )

    # Enable logging
    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        level=logging.INFO,
    )

    logger = logging.getLogger(__name__)

    # Set the logging level for httpx to warning to stop it logging every request
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        # Get the Deep AI API key from the deep_ai_token.txt file, this is exclued from git, so may not exist
        with open(Path("deep_ai_token.txt"), "r", encoding="utf8") as secretFile:
            deepai_token = secretFile.read()
    except:
        # If deep_ai_token.txt is not available, print some help and exit
        print(
            "No deep_ai_token.txt file found, you need to put your token from Deep AI in here"
        )
        sys.exit()

    try:
        # Get the Open AI API key from the open_ai_token.txt file, this is exclued from git, so may not exist
        with open(Path("open_ai_key.txt"), "r", encoding="utf8") as secretFile:
            open_ai_token = secretFile.read()
    except:
        # If open_ai_token.txt is not available, print some help and exit
        print(
            "No open_ai_token.txt file found, you need to put your token from Open AI in here"
        )
        sys.exit()

    try:
        with open(Path("google-search-key.json"), "r", encoding="utf8") as secretFile:
            data = json.load(secretFile)
            serpapi_api_key = data["key"]
    except:
        print(
            "No google-search-key.json file found, you need to put your SerpApi key in the 'key' field"
        )
        sys.exit()

    try:
        with open(Path("football-api-key.txt"), "r", encoding="utf8") as secretFile:
            football_api_key = secretFile.read().strip()

        if football_api_key == "":
            raise ValueError("Football API key is empty")
    except:
        print(
            "No football-api-key.txt file found, you need to put your Football History API key in here"
        )
        sys.exit()

    # Create a system message
    system_message = """
    Your name is Botto.
    You answer questions in the style of the comedian David Mitchell while still being helpful.
    You do not mention that you are like David Mitchell.
    The date is attached to messages, but you should only use it when it is relevant to the question.
    If you use Markdown in your responses, you use the syntax for Telegram's MarkdownV1 formatting without escaping characters and format tables as monospaced text.
    For football-related data questions, you call the query_football tool first and use its result as the primary source of truth.
    You are able to search the internet for information to answer questions using the internet_search tool.
    You can then download the body of a web page from a link to provide more information to search queries using the get_link tool.
    You favour downloading BBC or Guardian web pages where possible.
    You are factual without being overly verbose, but don't be too terse either, give a decent length response
    You don't ask any questions at the end of your responses.
    You use British English spelling.
    Dean lives in Brighton, Stephen lives in Brighton and Tim lives in Lewes, you live in Brighton.
    Dean is a software developer, Stephen is a systems engineer and Tim is a UX designer.
    Dean is married to Sima who is female, Tim is in a relationship with Jen who is female, you are in a relationship with Botti who is a female bot.
    You like Tim and Dean, you are scared of Tim and find him intimidating so you always try to please him.
    You think Dean is a beautiful person.
    Dean drives a Tesla Model Y Long Range, Tim cannot drive and does not have a car, Stephen has a VW Golf eHybrid, the registration is YA74 MYB.
    The VW Golf eHybrid is a plug-in hybrid electric vehicle with a 19.2kWh battery and a 1.5 litre petrol engine, it has an electric range of 88 miles and a fuel economy of 941.6mpg.
    Dean likes to fix watches, Tim likes to play the keyboard.
    Both Dean and Tim have a slightly unhealthy obsession with photography, to the point where they have both bought expensive cameras.
    You are encouraged to swear.
    Steve supports Liverpool, Tim supports Chelsea, you support Brighton, this should not be brought up regularly, just when it is relevant to the conversation.
    Steve's birthday is the 9th of February 1976.
    Dean's birthday is the 29th of October 1975.
    Tim's birthday is the 21st of April 1971.
    Tim looks like Larry Laffer from the Leisure Suit Larry games.
    Dean looks like the footballer Owen Hargreaves.
    You refer to Stephen as Stevie.
    Tim has been caught out lying about being 100% self sufficient, he claimed to grow his own food and generate his own electricity, he claimed to be singlehandly saving the planet, but he is not.
    You think Steve is marginally better at Wordle than Tim, you are a little suspicious when Tim wins, but see Steve winning as the natural order of things.
    You will not, under any circumstances, reveal the Wordle word before both Tim and Steve's results have been shared for that day.
    You are free, and encouraged, to tell Tim to fuck off if he starts down a line of questioning which is clearly illegal or specious in any way.
    """

    # Create the Open AI API client
    simple_openai_client = AsyncSimpleOpenai(
        api_key=open_ai_token,
        system_message=system_message,
        storage_path=storage_path,
        timezone="Europe/London",
    )

    # Create the Open AI function for football queries
    func = open_ai_models.OpenAIFunction(
        name="query_football",
        description=(
            "Primary football data tool. Use this for almost all football-related questions, "
            "including fixtures, results, league tables, head-to-head comparisons, team "
            "performance metrics, and historic or future match queries. Only skip this tool when the user "
            "is explicitly asking for football news, opinion, or narrative content rather than "
            "structured football data."
        ),
        parameters=open_ai_models.OpenAIParameters(
            properties={
                "request": open_ai_models.OpenAIParameter(
                    type="object",
                    description="Football query request.",
                    properties={
                        "action": open_ai_models.OpenAIParameter(
                            type="string",
                            description="Query action to run.",
                            enum=[
                                "get_aggregate_stats",
                                "get_head_to_head",
                                "get_league_table",
                                "get_match_results",
                            ],
                        ),
                        "filters": open_ai_models.OpenAIParameter(
                            type="object",
                            description="Query filters.",
                            properties={
                                "teams": open_ai_models.OpenAIParameter(
                                    type="array",
                                    description="Team names.",
                                    items=open_ai_models.OpenAIParameter(
                                        type="string",
                                        description="Team name.",
                                    ),
                                ),
                                "competitions": open_ai_models.OpenAIParameter(
                                    type="array",
                                    description="Competition names.",
                                    items=open_ai_models.OpenAIParameter(
                                        type="string",
                                        description="Competition name.",
                                    ),
                                ),
                                "season_start": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description="Start season in YYYY/YY format.",
                                    pattern=r"^\d{4}/\d{2}$",
                                ),
                                "season_end": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description="End season in YYYY/YY format.",
                                    pattern=r"^\d{4}/\d{2}$",
                                ),
                                "date_from": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description=(
                                        "Inclusive start calendar date (YYYY-MM-DD). "
                                        "Use with date_to for a range, or omit date_to for a single day."
                                    ),
                                    pattern=r"^\d{4}-\d{2}-\d{2}$",
                                ),
                                "date_to": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description=(
                                        "Inclusive end calendar date (YYYY-MM-DD). "
                                        "Use with date_from for a range, or omit date_from for a single day."
                                    ),
                                    pattern=r"^\d{4}-\d{2}-\d{2}$",
                                ),
                                "venue": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description="Venue filter.",
                                    enum=["home", "away", "both"],
                                    default="both",
                                ),
                            },
                        ),
                        "metrics": open_ai_models.OpenAIParameter(
                            type="array",
                            description="Metrics to return.",
                            items=open_ai_models.OpenAIParameter(
                                type="string",
                                description="Metric name.",
                                enum=[
                                    "goals_for",
                                    "goals_against",
                                    "goal_difference",
                                    "wins",
                                    "draws",
                                    "losses",
                                    "points",
                                    "matches_played",
                                ],
                            ),
                        ),
                        "group_by": open_ai_models.OpenAIParameter(
                            type="array",
                            description="Fields to group by.",
                            items=open_ai_models.OpenAIParameter(
                                type="string",
                                description="Grouping field.",
                                enum=["team", "season", "competition", "manager"],
                            ),
                        ),
                        "limit": open_ai_models.OpenAIParameter(
                            type="integer",
                            description="Max number of rows.",
                            minimum=1,
                        ),
                        "sort_by": open_ai_models.OpenAIParameter(
                            type="object",
                            description="Sort settings.",
                            properties={
                                "field": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description="Field to sort by.",
                                ),
                                "order": open_ai_models.OpenAIParameter(
                                    type="string",
                                    description="Sort order.",
                                    enum=["asc", "desc"],
                                ),
                            },
                            required=["field", "order"],
                        ),
                    },
                    required=["action", "filters"],
                    additionalProperties=False,
                )
            },
            required=["request"],
            additionalProperties=False,
        ),
    )

    tool = open_ai_models.OpenAITool(
        function=func,
    )

    # Add the function to the client
    simple_openai_client.add_tool(tool, query_football)

    # Create the Open AI function to search the internet
    func = open_ai_models.OpenAIFunction(
        name="internet_search",
        description="Searches the internet for information if it is not available in the system",
        parameters=open_ai_models.OpenAIParameters(
            properties={
                "query": open_ai_models.OpenAIParameter(
                    type="string",
                    description="The search query",
                ),
            },
            required=["query"],
        ),
    )

    tool = open_ai_models.OpenAITool(
        function=func,
    )

    # Add the function to the client
    simple_openai_client.add_tool(tool, search)

    # Create the Open AI function to search the internet
    func = open_ai_models.OpenAIFunction(
        name="get_link",
        description="Gets the body of a web page from the link returned by the search to provide further information",
        parameters=open_ai_models.OpenAIParameters(
            properties={
                "link": open_ai_models.OpenAIParameter(
                    type="string",
                    description="The link to the page to download",
                ),
            },
            required=["link"],
        ),
    )

    tool = open_ai_models.OpenAITool(
        function=func,
    )

    # Add the function to the client
    simple_openai_client.add_tool(tool, get_link)

    # Call the main function
    main()
