"""Telegram Bot 命令与回调处理器。"""

from __future__ import annotations

import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.config.settings import settings
from app.services import import_export_service, subscription_service, user_service
from app.utils.logger import logger
from app.utils.validators import is_valid_rss_url, sanitize_keywords, validate_interval

# ────────────── 用户状态管理 ──────────────
# 简单的会话状态，用于多步交互
_user_states: dict[int, dict] = {}


def get_handlers() -> list:
    """返回所有 Telegram Handler。"""
    return [
        CommandHandler("start", cmd_start),
        CommandHandler("help", cmd_help),
        CommandHandler("add", cmd_add),
        CommandHandler("list", cmd_list),
        CommandHandler("interval", cmd_interval),
        CommandHandler("export", cmd_export),
        CommandHandler("import_file", cmd_import),
        CommandHandler("unsubscribe_all", cmd_unsubscribe_all),
        CommandHandler("menu", cmd_menu),  # 新增：主菜单命令
        CallbackQueryHandler(callback_handler),
        MessageHandler(filters.Document.ALL, handle_document),
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_input),
    ]


# ────────────── 菜单工具函数 ──────────────
# 新增：通用返回主菜单按钮
def _back_button() -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton("🏠 返回主菜单", callback_data="back_to_main")]

def _main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ 添加订阅", callback_data="menu_add"),
         InlineKeyboardButton("📋 我的订阅", callback_data="menu_list")],
        [InlineKeyboardButton("⏱ 间隔设置", callback_data="menu_interval"),
         InlineKeyboardButton("📦 导入导出", callback_data="menu_io")],
        [InlineKeyboardButton("❓ 帮助", callback_data="menu_help"),
         InlineKeyboardButton("🗑 一键退订", callback_data="menu_unsub_all")],
    ])

# 新增：直接返回主菜单命令
async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """快速返回主菜单"""
    await cmd_start(update, context)

# ────────────── /start ──────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    await user_service.get_or_create_user(user_id)

    text = (
        "👋 欢迎使用 RSS 关键词订阅推送机器人！\n\n"
        "我可以帮你监控 RSS 源，按关键词过滤后自动推送到这里或你的频道。\n\n"
        "请选择操作或直接使用命令："
    )
    await update.message.reply_text(text, reply_markup=_main_menu_keyboard())


# ────────────── /help ──────────────

async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "📖 *使用手册*\n\n"
        "*基础命令：*\n"
        "/start \\- 启动机器人，显示菜单\n"
        "/menu \\- 快速返回主菜单\n"  # 新增：文档说明
        "/add <URL> \\[关键词1 关键词2...\\] \\[@频道\\] \\- 添加订阅\n"
        "/list \\- 查看所有订阅\n"
        "/interval <秒数> \\[订阅ID\\] \\- 设置刷新间隔\n"
        "/export \\- 导出订阅和关键词\n"
        "/unsubscribe\\_all \\- 删除所有订阅\n\n"
        "*添加订阅示例：*\n"
        "• `/add https://example.com/rss` \\- 全量订阅\n"
        "• `/add https://example.com/rss AI 大模型` \\- 关键词过滤\n"
        "• `/add https://example.com/rss AI @mychannel` \\- 推送到频道\n\n"
        "*关键词规则：*\n"
        "• 多关键词为「或」逻辑，任一匹配即推送\n"
        "• 无关键词 \\= 全量推送所有新内容\n"
        "• 进入订阅详情可管理关键词\n\n"
        "*导入导出：*\n"
        "• 发送 .opml 文件批量导入 RSS 源\n"
        "• 发送 .txt 文件导入关键词配置\n"
        "• /export 同时导出两种格式\n\n"
        "*刷新间隔：*\n"
        f"• 普通用户最小 {settings.user_min_interval} 秒\n"
        f"• 管理员最小 {settings.admin_min_interval} 秒"
    )
    # 修改：添加返回主菜单按钮
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── /add ──────────────

async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    await user_service.get_or_create_user(user_id)

    args = context.args or []
    if not args:
        await update.message.reply_text(
            "用法：/add <RSS_URL> [关键词1 关键词2...] [@频道]\n"
            "示例：/add https://example.com/rss AI 大模型 @mychannel",
            reply_markup=InlineKeyboardMarkup([_back_button()])  # 新增
        )
        return

    rss_url = args[0]
    if not is_valid_rss_url(rss_url):
        await update.message.reply_text("❌ 无效的 RSS 地址，请输入有效的 HTTP/HTTPS 链接", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    # 解析频道和关键词
    target_chat_id = str(update.effective_chat.id)
    target_username = None
    keywords = []

    for arg in args[1:]:
        if arg.startswith("@"):
            target_username = arg
            target_chat_id = arg
        else:
            keywords.append(arg)

    sub, error = await subscription_service.add_subscription(
        user_id=user_id,
        rss_url=rss_url,
        keywords=keywords,
        target_chat_id=target_chat_id,
        target_username=target_username,
    )

    if error:
        await update.message.reply_text(f"❌ {error}", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    kw_text = "、".join(keywords) if keywords else "无（全量订阅）"
    target_text = target_username or "私聊"
    await update.message.reply_text(
        f"✅ 订阅添加成功！\n\n"
        f"📡 RSS: {rss_url}\n"
        f"🔑 关键词: {kw_text}\n"
        f"📍 推送目标: {target_text}\n"
        f"⏱ 刷新间隔: {sub.interval}秒",
        reply_markup=InlineKeyboardMarkup([_back_button()])  # 新增
    )


# ────────────── /list ──────────────

async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    subs = await subscription_service.list_subscriptions(user_id)

    if not subs:
        await update.message.reply_text("📭 你还没有任何订阅，使用 /add 添加", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    for sub in subs:
        kws = [kw.keyword for kw in sub.keywords]
        kw_text = "、".join(kws) if kws else "无（全量）"
        status = "✅ 启用" if sub.status else "❌ 禁用"
        target = sub.target_username or "私聊"
        error_text = f"\n⚠️ 上次错误: {sub.last_error}" if sub.last_error else ""

        text = (
            f"📡 #{sub.id} {sub.rss_url}\n"
            f"状态: {status} | 间隔: {sub.interval}秒\n"
            f"关键词: {kw_text}\n"
            f"推送目标: {target}{error_text}"
        )

        # 修改：订阅详情键盘添加返回主菜单
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔑 关键词", callback_data=f"kw_{sub.id}"),
                InlineKeyboardButton("⏱ 间隔", callback_data=f"intv_{sub.id}"),
            ],
            [
                InlineKeyboardButton(
                    "⏸ 禁用" if sub.status else "▶️ 启用",
                    callback_data=f"toggle_{sub.id}",
                ),
                InlineKeyboardButton("🗑 删除", callback_data=f"del_{sub.id}"),
            ],
            _back_button()  # 新增
        ])

        await update.message.reply_text(text, reply_markup=keyboard)


# ────────────── /interval ──────────────

async def cmd_interval(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    is_admin = await user_service.is_admin(user_id)
    args = context.args or []

    if not args:
        await update.message.reply_text(
            "用法：/interval <秒数> [订阅ID]\n"
            "• 无订阅ID → 设置全局默认间隔\n"
            "• 有订阅ID → 设置该订阅间隔",
            reply_markup=InlineKeyboardMarkup([_back_button()])  # 新增
        )
        return

    try:
        seconds = int(args[0])
    except ValueError:
        await update.message.reply_text("❌ 间隔必须为整数", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    valid, err = validate_interval(seconds, is_admin, settings.user_min_interval, settings.admin_min_interval)
    if not valid:
        await update.message.reply_text(f"❌ {err}", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    if len(args) >= 2:
        try:
            sub_id = int(args[1])
        except ValueError:
            await update.message.reply_text("❌ 订阅ID必须为整数", reply_markup=InlineKeyboardMarkup([_back_button()]))
            return
        ok, err = await subscription_service.update_interval(user_id, sub_id, seconds)
        if not ok:
            await update.message.reply_text(f"❌ {err}", reply_markup=InlineKeyboardMarkup([_back_button()]))
        else:
            await update.message.reply_text(f"✅ 订阅 #{sub_id} 刷新间隔已设置为 {seconds} 秒", reply_markup=InlineKeyboardMarkup([_back_button()]))
    else:
        await subscription_service.update_default_interval(user_id, seconds)
        await update.message.reply_text(f"✅ 全局默认刷新间隔已设置为 {seconds} 秒", reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── /export ──────────────

async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    chat_id = str(update.effective_chat.id)

    opml_path = await import_export_service.export_opml(user_id)
    txt_path = await import_export_service.export_keywords_txt(user_id)

    if not opml_path and not txt_path:
        await update.message.reply_text("📭 暂无订阅可导出", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    from app.bot.telegram.channel import TelegramChannel
    channel = TelegramChannel(context.bot)

    if opml_path:
        await channel.send_file(chat_id, opml_path, os.path.basename(opml_path))
    if txt_path:
        await channel.send_file(chat_id, txt_path, os.path.basename(txt_path))

    await update.message.reply_text("✅ 导出完成", reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── /import (via document) ──────────────

async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("📎 请直接发送 .opml 或 .txt 文件给我，我会自动识别并导入", reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── /unsubscribe_all ──────────────

async def cmd_unsubscribe_all(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    # 修改：添加返回主菜单按钮
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⚠️ 确认删除所有订阅", callback_data="confirm_unsub_all"),
            InlineKeyboardButton("取消", callback_data="cancel"),
        ],
        _back_button()  # 新增
    ])
    await update.message.reply_text(
        "⚠️ 即将删除你的所有订阅！\n"
        "删除前会自动导出关键词配置备份。\n"
        "此操作不可恢复，确认继续？",
        reply_markup=keyboard,
    )


# ────────────── 文件上传处理 ──────────────

async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    await user_service.get_or_create_user(user_id)

    doc = update.message.document
    file_name = doc.file_name or ""

    file = await context.bot.get_file(doc.file_id)
    file_bytes = await file.download_as_bytearray()
    content = file_bytes.decode("utf-8", errors="replace")

    if file_name.endswith(".opml"):
        await _handle_opml_import(update, user_id, content)
    elif file_name.endswith(".txt"):
        await _handle_txt_import(update, user_id, content)
    else:
        await update.message.reply_text("❌ 仅支持 .opml 和 .txt 格式的文件", reply_markup=InlineKeyboardMarkup([_back_button()]))


async def _handle_opml_import(update: Update, user_id: int, content: str) -> None:
    result = await import_export_service.import_opml(user_id, content)
    success_count, fail_count, errors, urls = result  # type: ignore

    added = 0
    for url in urls:
        sub, err = await subscription_service.add_subscription(
            user_id=user_id,
            rss_url=url,
            keywords=[],
            target_chat_id=str(update.effective_chat.id),
        )
        if sub:
            added += 1

    msg = f"✅ OPML 导入完成\n解析成功: {success_count} | 新增: {added} | 失败: {fail_count}"
    if errors:
        msg += "\n\n错误详情:\n" + "\n".join(errors[:10])
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup([_back_button()]))


async def _handle_txt_import(update: Update, user_id: int, content: str) -> None:
    results, errors = import_export_service.parse_keywords_txt(content)

    added = 0
    for rss_url, keywords in results:
        sub, err = await subscription_service.add_subscription(
            user_id=user_id,
            rss_url=rss_url,
            keywords=keywords,
            target_chat_id=str(update.effective_chat.id),
        )
        if sub:
            added += 1

    msg = f"✅ TXT 导入完成\n解析: {len(results)} 条 | 新增: {added}"
    if errors:
        msg += "\n\n错误详情:\n" + "\n".join(errors[:10])
    await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── 文本输入处理（多步交互） ──────────────

async def handle_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    state = _user_states.get(user_id)
    if not state:
        return

    text = update.message.text.strip()
    action = state.get("action")

    if action == "add_keyword":
        sub_id = state["sub_id"]
        keywords = sanitize_keywords(text)
        if not keywords:
            await update.message.reply_text("❌ 请输入有效的关键词", reply_markup=InlineKeyboardMarkup([_back_button()]))
            return

        added = []
        for kw in keywords:
            ok, err = await subscription_service.add_keyword(user_id, sub_id, kw)
            if ok:
                added.append(kw)

        _user_states.pop(user_id, None)
        if added:
            await update.message.reply_text(f"✅ 已添加关键词: {', '.join(added)}", reply_markup=InlineKeyboardMarkup([_back_button()]))
        else:
            await update.message.reply_text("❌ 关键词添加失败（可能已存在）", reply_markup=InlineKeyboardMarkup([_back_button()]))

    elif action == "set_interval":
        sub_id = state.get("sub_id")
        is_admin = await user_service.is_admin(user_id)
        try:
            seconds = int(text)
        except ValueError:
            await update.message.reply_text("❌ 请输入整数", reply_markup=InlineKeyboardMarkup([_back_button()]))
            return

        valid, err = validate_interval(seconds, is_admin, settings.user_min_interval, settings.admin_min_interval)
        if not valid:
            await update.message.reply_text(f"❌ {err}", reply_markup=InlineKeyboardMarkup([_back_button()]))
            _user_states.pop(user_id, None)
            return

        if sub_id:
            ok, err = await subscription_service.update_interval(user_id, sub_id, seconds)
            msg = f"✅ 订阅 #{sub_id} 间隔已设为 {seconds} 秒" if ok else f"❌ {err}"
        else:
            await subscription_service.update_default_interval(user_id, seconds)
            msg = f"✅ 全局默认间隔已设为 {seconds} 秒"

        _user_states.pop(user_id, None)
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup([_back_button()]))


# ────────────── 回调按钮处理 ──────────────

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    data = query.data

    # 新增：返回主菜单核心逻辑
    if data == "back_to_main":
        _user_states.pop(user_id, None)  # 清空所有交互状态
        await query.edit_message_text(
            text=(
                "👋 欢迎使用 RSS 关键词订阅推送机器人！\n\n"
                "我可以帮你监控 RSS 源，按关键词过滤后自动推送到这里或你的频道。\n\n"
                "请选择操作或直接使用命令："
            ),
            reply_markup=_main_menu_keyboard()
        )

    # 主菜单
    elif data == "menu_add":
        await query.edit_message_text(
            "请使用命令添加订阅：\n/add <RSS_URL> [关键词1 关键词2...] [@频道]",
            reply_markup=InlineKeyboardMarkup([_back_button()])  # 新增
        )
    elif data == "menu_list":
        subs = await subscription_service.list_subscriptions(user_id)
        if not subs:
            await query.edit_message_text("📭 暂无订阅", reply_markup=InlineKeyboardMarkup([_back_button()]))
            return
        await query.edit_message_text(f"📋 共 {len(subs)} 条订阅，详情如下 ↓", reply_markup=InlineKeyboardMarkup([_back_button()]))
        # 发送每条订阅详情
        for sub in subs:
            await _send_sub_detail(query.message.chat_id, sub, context)

    elif data == "menu_interval":
        _user_states[user_id] = {"action": "set_interval", "sub_id": None}
        await query.edit_message_text("请输入全局默认刷新间隔（秒）：", reply_markup=InlineKeyboardMarkup([_back_button()]))  # 新增

    elif data == "menu_io":
        # 修改：添加返回按钮
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📤 导出", callback_data="do_export"),
             InlineKeyboardButton("📥 导入", callback_data="do_import")],
            _back_button()  # 新增
        ])
        await query.edit_message_text("选择操作：", reply_markup=keyboard)

    elif data == "menu_help":
        await query.edit_message_text(
            "📖 发送 /help 查看完整使用手册",
            reply_markup=InlineKeyboardMarkup([_back_button()])  # 新增
        )

    elif data == "menu_unsub_all":
        # 修改：添加返回按钮
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⚠️ 确认删除", callback_data="confirm_unsub_all"),
                InlineKeyboardButton("取消", callback_data="cancel"),
            ],
            _back_button()  # 新增
        ])
        await query.edit_message_text("⚠️ 确认删除所有订阅？", reply_markup=keyboard)

    elif data == "do_export":
        await _do_export(query, user_id, context)

    elif data == "do_import":
        await query.edit_message_text("📎 请直接发送 .opml 或 .txt 文件", reply_markup=InlineKeyboardMarkup([_back_button()]))  # 新增

    elif data == "confirm_unsub_all":
        await _do_unsubscribe_all(query, user_id, context)

    elif data == "cancel":
        _user_states.pop(user_id, None)
        await query.edit_message_text("已取消", reply_markup=InlineKeyboardMarkup([_back_button()]))  # 新增

    # 订阅操作
    elif data.startswith("toggle_"):
        sub_id = int(data.split("_")[1])
        ok, err, new_status = await subscription_service.toggle_subscription(user_id, sub_id)
        if ok:
            status_text = "✅ 已启用" if new_status else "⏸ 已禁用"
            await query.edit_message_text(f"{status_text} 订阅 #{sub_id}", reply_markup=InlineKeyboardMarkup([_back_button()]))
        else:
            await query.edit_message_text(f"❌ {err}", reply_markup=InlineKeyboardMarkup([_back_button()]))

    elif data.startswith("del_"):
        sub_id = int(data.split("_")[1])
        # 修改：添加返回按钮
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("确认删除", callback_data=f"confirm_del_{sub_id}"),
                InlineKeyboardButton("取消", callback_data="cancel"),
            ],
            _back_button()  # 新增
        ])
        await query.edit_message_text(f"确认删除订阅 #{sub_id}？", reply_markup=keyboard)

    elif data.startswith("confirm_del_"):
        sub_id = int(data.split("_")[2])
        ok, err = await subscription_service.delete_subscription(user_id, sub_id)
        await query.edit_message_text(
            f"✅ 订阅 #{sub_id} 已删除" if ok else f"❌ {err}",
            reply_markup=InlineKeyboardMarkup([_back_button()])
        )

    elif data.startswith("kw_"):
        sub_id = int(data.split("_")[1])
        await _show_keyword_menu(query, user_id, sub_id)

    elif data.startswith("intv_"):
        sub_id = int(data.split("_")[1])
        _user_states[user_id] = {"action": "set_interval", "sub_id": sub_id}
        await query.edit_message_text(f"请输入订阅 #{sub_id} 的刷新间隔（秒）：", reply_markup=InlineKeyboardMarkup([_back_button()]))  # 新增

    elif data.startswith("addkw_"):
        sub_id = int(data.split("_")[1])
        _user_states[user_id] = {"action": "add_keyword", "sub_id": sub_id}
        await query.edit_message_text("请输入要添加的关键词（空格分隔多个）：", reply_markup=InlineKeyboardMarkup([_back_button()]))  # 新增

    elif data.startswith("clearkw_"):
        sub_id = int(data.split("_")[1])
        ok, err = await subscription_service.clear_keywords(user_id, sub_id)
        await query.edit_message_text(
            f"✅ 订阅 #{sub_id} 关键词已清空" if ok else f"❌ {err}",
            reply_markup=InlineKeyboardMarkup([_back_button()])
        )

    elif data.startswith("delkw_"):
        parts = data.split("_")
        sub_id = int(parts[1])
        kw_id = int(parts[2])
        ok, err = await subscription_service.remove_keyword(user_id, sub_id, kw_id)
        if ok:
            await _show_keyword_menu(query, user_id, sub_id)
        else:
            await query.edit_message_text(f"❌ {err}", reply_markup=InlineKeyboardMarkup([_back_button()]))


async def _send_sub_detail(chat_id: int, sub, context: ContextTypes.DEFAULT_TYPE) -> None:
    kws = [kw.keyword for kw in sub.keywords]
    kw_text = "、".join(kws) if kws else "无（全量）"
    status = "✅ 启用" if sub.status else "❌ 禁用"
    target = sub.target_username or "私聊"
    error_text = f"\n⚠️ 上次错误: {sub.last_error}" if sub.last_error else ""

    text = (
        f"📡 #{sub.id} {sub.rss_url}\n"
        f"状态: {status} | 间隔: {sub.interval}秒\n"
        f"关键词: {kw_text}\n"
        f"推送目标: {target}{error_text}"
    )

    # 修改：添加返回主菜单
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔑 关键词", callback_data=f"kw_{sub.id}"),
            InlineKeyboardButton("⏱ 间隔", callback_data=f"intv_{sub.id}"),
        ],
        [
            InlineKeyboardButton(
                "⏸ 禁用" if sub.status else "▶️ 启用",
                callback_data=f"toggle_{sub.id}",
            ),
            InlineKeyboardButton("🗑 删除", callback_data=f"del_{sub.id}"),
        ],
        _back_button()  # 新增
    ])

    await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)


async def _show_keyword_menu(query, user_id: int, sub_id: int) -> None:
    subs = await subscription_service.list_subscriptions(user_id)
    sub = next((s for s in subs if s.id == sub_id), None)
    if not sub:
        await query.edit_message_text("❌ 订阅不存在", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    kws = sub.keywords
    buttons = []
    for kw in kws:
        buttons.append([InlineKeyboardButton(
            f"❌ {kw.keyword}", callback_data=f"delkw_{sub_id}_{kw.id}"
        )])

    buttons.append([
        InlineKeyboardButton("➕ 添加关键词", callback_data=f"addkw_{sub_id}"),
        InlineKeyboardButton("🗑 清空全部", callback_data=f"clearkw_{sub_id}"),
    ])
    buttons.append(_back_button())  # 新增：关键词管理页添加返回

    kw_text = "、".join(kw.keyword for kw in kws) if kws else "无"
    await query.edit_message_text(
        f"🔑 订阅 #{sub_id} 关键词管理\n当前关键词: {kw_text}\n\n点击关键词可删除：",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def _do_export(query, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = query.message.chat_id
    from app.bot.telegram.channel import TelegramChannel
    channel = TelegramChannel(context.bot)

    opml_path = await import_export_service.export_opml(user_id)
    txt_path = await import_export_service.export_keywords_txt(user_id)

    if not opml_path and not txt_path:
        await query.edit_message_text("📭 暂无订阅可导出", reply_markup=InlineKeyboardMarkup([_back_button()]))
        return

    await query.edit_message_text("📤 正在导出...")
    if opml_path:
        await channel.send_file(str(chat_id), opml_path, os.path.basename(opml_path))
    if txt_path:
        await channel.send_file(str(chat_id), txt_path, os.path.basename(txt_path))


async def _do_unsubscribe_all(query, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = query.message.chat_id
    from app.bot.telegram.channel import TelegramChannel
    channel = TelegramChannel(context.bot)

    # 先导出备份
    txt_path = await import_export_service.export_keywords_txt(user_id)
    if txt_path:
        await channel.send_file(str(chat_id), txt_path, os.path.basename(txt_path))

    count = await subscription_service.delete_all_subscriptions(user_id)
    await query.edit_message_text(f"✅ 已删除 {count} 条订阅，关键词配置备份已发送", reply_markup=InlineKeyboardMarkup([_back_button()]))