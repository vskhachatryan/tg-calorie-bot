import asyncio
import logging
import os

from aiohttp import web

import bot as bot_module

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

async def handle_webhook(request: web.Request) -> web.Response:
    try:
        update = await request.json()
        logging.info(f"Получено обновление: {update.get('update_id')}")
        await bot_module.dp.feed_raw_update(bot=bot_module.bot, update=update)
        return web.Response(text="OK")
    except Exception as e:
        logging.error(f"ОШИБКА WEBHOOK: {e}")
        return web.Response(text="OK")

async def handle_health(request: web.Request) -> web.Response:
    return web.Response(text="OK")

async def main():
    app = web.Application()
    app.router.add_post("/webhook", handle_webhook)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/", handle_health)

    port = int(os.environ.get("PORT", 10000))

    public_url = os.environ.get("RENDER_EXTERNAL_URL")
    if public_url:
        webhook_url = f"{public_url}/webhook"
        await bot_module.bot.set_webhook(webhook_url)
        logging.info(f"Webhook установлен: {webhook_url}")

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logging.info(f"Сервер запущен на порту {port}")

    await asyncio.Event().wait()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Сервер остановлен.")