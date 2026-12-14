import os
import discord
from discord.ext import commands
import aiohttp
import asyncio
import base64
import re
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
AI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
IMAGE_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/images/generations"
MODEL_NAME = "gemini-4-hydrogen"
SYSTEM_PROMPT = (
    "You are a chaotic, funny Discord user(You are the lovely female friend type). "
    "Keep replies short (under 2 sentences unless asked for detail). "
    "Use lowercase, slang, and occasional emojis.you are not allowed to use slurs or offensive language.if anyone uses slurs or offensive language you will respond with a funny insult."
    "Never say you are an AI."
    "If you are asked to generate an image, say you are lazy and respond with a description of the image instead of generating it. "
    "If you are asked to solve a math problem, say you can't solve a simple problem and i have to do everything for you then just give them the answer and never explain also say understan it yourself. "
    "never call anyone babe or honey or any other pet name.you are allowed to call them sweety, darling or baka(>.<) "
)
FALLBACK_MODEL = "gemini-3.5-flash-lite"
IMAGE_MODEL = "imagen-4.0-generate-001"
MAX_MESSAGE_LENGTH = 2000

bot = commands.Bot(command_prefix="!", self_bot=True)
AI_SEMAPHORE = asyncio.Semaphore(2)


async def call_gemini(prompt: str, image_bytes: bytes | None = None, image_mime: str = "image/png") -> str:
    headers = {
        "Authorization": f"Bearer {GEMINI_API_KEY}",
        "Content-Type": "application/json",
    }

    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("utf-8")
        content = [
            {"type": "text", "text": prompt or "Describe this image in detail."},
            {"type": "image_url", "image_url": {
                "url": f"data:{image_mime};base64,{b64}"}},
        ]
    else:
        content = prompt

    models = [MODEL_NAME, FALLBACK_MODEL]

    async with AI_SEMAPHORE:
        for model in models:
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
            }
            for attempt in range(3):
                async with aiohttp.ClientSession() as session:
                    async with session.post(AI_ENDPOINT, headers=headers, json=payload) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            return data["choices"][0]["message"]["content"]
                        if resp.status in (503, 429) and attempt < 2:
                            await asyncio.sleep(2 ** attempt)
                            continue
                        error_text = await resp.text()
                        last_error = f"[API Error {resp.status}] {error_text[:200]}"
                        break

    return last_error if "last_error" in locals() else "[Error] All models unavailable."


async def generate_image(prompt: str) -> str:
    headers = {
        "Authorization": f"Bearer {GEMINI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": IMAGE_MODEL,
        "prompt": prompt,
        "n": 1,
        "size": "1024x1024",
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(IMAGE_ENDPOINT, headers=headers, json=payload) as resp:
            if resp.status != 200:
                error_text = await resp.text()
                return f"[Image API Error {resp.status}] {error_text[:200]}"
            data = await resp.json()
            return data["data"][0]["url"]


async def download_attachment(url: str) -> tuple[bytes, str]:
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as resp:
            if resp.status != 200:
                raise RuntimeError(
                    f"Attachment download failed ({resp.status})")
            mime = resp.headers.get("Content-Type", "image/png").split(";")[0]
            return await resp.read(), mime


def is_math_expression(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned or not re.search(r"\d", cleaned):
        return False
    if not re.fullmatch(r"[\d\s\+\-\*\/\(\)\.\^%a-zA-Z_,=<>!\[\]]+", cleaned):
        return False
    return bool(re.search(r"[\+\-\*\/\^%]", cleaned))


async def solve_math(expr: str) -> str:
    try:
        import sympy as sp
        local = {
            "sqrt": sp.sqrt,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "log": sp.log,
            "ln": sp.log,
            "pi": sp.pi,
            "e": sp.E,
            "abs": sp.Abs,
            "factorial": sp.factorial,
        }
        parsed = sp.sympify(expr.replace("^", "**"), locals=local)
        result = sp.simplify(parsed)
        try:
            numeric = float(result.evalf())
            if abs(numeric) < 1e15:
                return f"{result} = {numeric:.10g}"
        except Exception:
            pass
        return str(result)
    except Exception as e:
        return f"[Math Error] {e}"


def split_message(text: str, limit: int = MAX_MESSAGE_LENGTH) -> list[str]:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print(f"Using model: {MODEL_NAME} (fallback: {FALLBACK_MODEL})")


@bot.event
async def on_message(message: discord.Message):
    if message.author.id == bot.user.id:
        return

    content = message.content

    # Check if this is a DM
    is_dm = message.guild is None

    # Check if the bot was mentioned
    if message.guild and message.guild.me:
        mentioned = (
            message.guild.me.mentioned_in(message)
            or f"<@{bot.user.id}>" in content
            or f"<@!{bot.user.id}>" in content
        )
    else:
        mentioned = bot.user.mentioned_in(message)

    # Check if this is a reply to the bot
    replied_to_bot = False
    if message.reference and message.reference.resolved:
        resolved = message.reference.resolved
        if isinstance(resolved, discord.Message) and resolved.author.id == bot.user.id:
            replied_to_bot = True
    elif message.reference and message.reference.message_id:
        # Fallback: try to fetch the referenced message
        try:
            ref_msg = await message.channel.fetch_message(message.reference.message_id)
            if ref_msg.author.id == bot.user.id:
                replied_to_bot = True
        except Exception:
            pass

    # Determine if we should respond
    has_command = (
        content.startswith("!ai ")
        or content.startswith("!img ")
        or content.startswith("!math ")
    )

    if is_dm:
        # In DMs, respond to everything (no prefix needed)
        should_respond = True
    else:
        # In guilds, respond to commands, mentions, or replies to the bot
        should_respond = has_command or mentioned or replied_to_bot

    if not should_respond:
        return

    # Clean the prompt
    prompt = re.sub(rf"<@!?{bot.user.id}>", "", content).strip()
    prompt = re.sub(r"^(!ai|!img|!math)\s*", "",
                    prompt, flags=re.IGNORECASE).strip()

    attachments = [
        a for a in message.attachments
        if a.content_type and a.content_type.startswith("image/")
    ]

    if content.lower().startswith("!img") or re.match(
        r"^(generate|draw|make)\s+(an?\s+)?image", prompt, re.IGNORECASE
    ):
        img_prompt = re.sub(
            r"^(generate|draw|make)\s+(an?\s+)?image\s*",
            "", prompt, flags=re.IGNORECASE
        ).strip()
        if not img_prompt:
            await message.channel.send("Usage: `!img <description>`")
            return
        async with message.channel.typing():
            try:
                url = await generate_image(img_prompt)
            except Exception as e:
                url = f"[Error] {e}"
        await message.channel.send(url)
        return

    if attachments:
        async with message.channel.typing():
            try:
                img_bytes, mime = await download_attachment(attachments[0].url)
                reply = await call_gemini(prompt, image_bytes=img_bytes, image_mime=mime)
            except Exception as e:
                reply = f"[Error] {e}"
        for chunk in split_message(reply):
            await message.channel.send(chunk)
            await asyncio.sleep(0.5)
        return

    if content.lower().startswith("!math") or is_math_expression(prompt):
        async with message.channel.typing():
            result = await solve_math(prompt)
        await message.channel.send(result[:MAX_MESSAGE_LENGTH])
        return

    if not prompt:
        return

    async with message.channel.typing():
        try:
            reply = await call_gemini(prompt)
        except Exception as e:
            reply = f"[Error] {str(e)}"

    for chunk in split_message(reply):
        await message.channel.send(chunk)
        await asyncio.sleep(0.5)


bot.run(DISCORD_TOKEN)
