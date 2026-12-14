# Discord Gemini Selfbot

A Discord selfbot that replies when mentioned, answers questions using Gemini, generates images, solves math expressions, and describes uploaded images.

> **Warning:** Using a selfbot (`self_bot=True`) violates Discord's Terms of Service and can result in account termination. Use at your own risk.

## Features

- Mention-triggered AI replies (no prefix needed)
- `!ai <prompt>` for direct AI chat
- `!img <prompt>` or "generate image of ..." to generate images
- `!math <expression>` or auto-detected math expressions solved locally with `sympy`
- Image upload support — describe/analyze attached images
- Automatic fallback model + retry on 503/429 rate errors
- Custom personality via `SYSTEM_PROMPT`

## Requirements

- Python 3.10+
- `discord.py-self`
- `aiohttp`
- `sympy`
- `pillow`
- `python-dotenv`

Install all dependencies:

```bash
pip install -r requirements.txt