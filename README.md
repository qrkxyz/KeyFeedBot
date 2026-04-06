# RSS 关键词订阅推送机器人

基于 Python 的 Telegram Bot，支持 RSS 源关键词过滤推送，多用户隔离，频道/群组推送。

## 功能特性

- RSS 源订阅管理（添加/删除/启停）
- 多关键词「或」逻辑过滤，支持全量订阅
- 私聊 + 频道/群组推送
- 多用户数据隔离，管理员权限体系
- OPML / TXT 批量导入导出
- 自定义刷新间隔（管理员最低1秒）
- 异常重试、自动熔断、用户通知
- SSRF 防护、SQL 注入防护
- Docker 一键部署

## 快速部署

### 1. 获取 Telegram Bot Token

在 Telegram 中找 [@BotFather](https://t.me/BotFather)，创建 Bot 并获取 Token。

### 2. 配置环境变量

```bash
cd deploy
cp .env.example .env
# 编辑 .env，填入 Bot Token 和管理员 UserID
```

### 3. Docker 部署

```bash
cd deploy
docker compose up -d
```

### 4. 查看日志

```bash
docker logs -f rss-keyword-bot
```

## 命令列表

| 命令 | 说明 |
|------|------|
| `/start` | 启动机器人，显示菜单 |
| `/help` | 完整使用手册 |
| `/add <URL> [关键词...] [@频道]` | 添加 RSS 订阅 |
| `/list` | 查看所有订阅 |
| `/interval <秒> [订阅ID]` | 设置刷新间隔 |
| `/export` | 导出订阅和关键词 |
| `/unsubscribe_all` | 删除所有订阅 |

直接发送 `.opml` 或 `.txt` 文件即可批量导入。

## 关键词配置 TXT 格式

```
https://example.com/rss1.xml
  关键词1
  关键词2
https://example.com/rss2.xml
  AI
  大模型
https://example.com/rss3.xml
```

- 无缩进行：RSS 地址
- 缩进行：该地址的关键词
- 无关键词的地址：全量订阅

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `TELEGRAM_BOT_TOKEN` | 必填 | Bot Token |
| `ADMIN_IDS` | 必填 | 管理员 UserID，逗号分隔 |
| `DEFAULT_INTERVAL` | 300 | 默认刷新间隔（秒） |
| `USER_MIN_INTERVAL` | 60 | 普通用户最小间隔 |
| `ADMIN_MIN_INTERVAL` | 1 | 管理员最小间隔 |
| `MAX_SUBSCRIPTION_PER_USER` | 50 | 单用户最大订阅数 |
| `MAX_CONCURRENT_FETCH` | 10 | 最大并发抓取数 |
| `LOG_LEVEL` | INFO | 日志级别 |
| `DATABASE_URL` | sqlite+aiosqlite:///data/rss_bot.db | 数据库地址 |

## 数据持久化

- 数据库：`./data/rss_bot.db`
- 日志：`./logs/`
- 容器重建不丢失数据（Docker 卷挂载）

## 更新

```bash
cd deploy
docker compose up -d --build
```

## 技术架构

```
app/
├── bot/              # 推送渠道（Telegram 实现 + 抽象基类）
├── core/             # RSS 抓取、关键词匹配、任务调度
├── models/           # SQLAlchemy ORM 模型
├── services/         # 业务服务层
├── config/           # 配置管理
├── utils/            # 日志、校验、SSRF 防护
└── main.py           # 入口
```

## 演示

演示bot
@rss_key_bot