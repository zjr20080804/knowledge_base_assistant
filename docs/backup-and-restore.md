# 备份、恢复与探活

> 目标：能回答三个问题 —— 数据丢了能恢复吗？多久能恢复？服务挂了谁知道？

---

## 一、备份什么、不备份什么

| 对象 | 备份吗 | 理由 |
|---|---|---|
| PostgreSQL（`ai_users`/`chat_sessions`/`chat_messages`/`kb_chunks_app`） | ✅ | 不可重建 |
| `./data`（knowledge 原文、上传文件） | ✅ | 向量可重算，原文丢了就真没了 |
| `.env`（密钥、连接串） | ✅ | 丢了要全部重配 |
| Redis 会话/检查点 | ❌ | 丢了用户重开即可 |
| 模型文件 | ❌ 单独同步 | 属于“资产分发”，不是备份 |
| 代码 / 镜像 | ❌ | Git / Registry 里有 |
| 日志 | ⚠️ 按需归档 | 审计用途，不算备份 |

**优先级：原文 > 业务表 > 向量表 > 会话。**

---

## 二、目录布局

```
demo/
├── scripts/backup/
│   ├── backup.ps1        ← 总入口（生成统一时间戳、调用分项、写 manifest、清理旧备份）
│   ├── 01-db.ps1         ← 数据库（pg_dump -Fc）
│   ├── 02-files.ps1      ← 文件（./data → tar.gz）
│   └── 03-env.ps1        ← 配置（.env）
└── docs/backup-and-restore.md   ← 本文件

E:\backups\demo\            ← 备份产物（项目外，最好另一块盘）
└── 2026-12-05_0200\        ← 只有“三步全成功”才会出现这个名字
    ├── db\kb.dump
    ├── files\data.tar.gz
    ├── env\env.txt
    └── manifest.txt
```

**为什么按“备份方式”拆三个脚本 + 三个子目录：**

| 原因 | 说明 |
|---|---|
| 恢复方式不同 | `pg_restore` / `tar -x` / 直接替换文件 |
| 失败可分辨 | 哪一步挂了看得出来，不用整体重跑 |
| 体积/频率不同 | 数据库天天变，文件很少变 |
| 时间戳统一 | 入口脚本生成一次 `yyyy-MM-dd_HHmm`，三个产物共用 |

**半成品不会以正式名字出现（原子提交）：**

```
① 三个步骤先写进 .staging-2026-12-05_0200\
② 全部成功 → 改名为 2026-12-05_0200\        （瞬间完成，原子）
③ 任何一步失败 → 改名为 2026-12-05_0200.failed\  （保留现场，但不参与“有效备份”）
```

好处：清理脚本和被恢复的人**只需要认正式名字**，永远不会拿到“只有数据库、没有文件”的残缺备份。`.failed` 与 `.staging-*` 由同一个清理逻辑在过期后删除。

---

## 三、执行

```powershell
cd E:\python\PythonProject\demo
.\scripts\backup\backup.ps1
```

自定义位置与保留天数：

```powershell
.\scripts\backup\backup.ps1 -BackupRoot D:\backups\demo -KeepDays 14
```

产物示例：

```
E:\backups\demo\2026-12-05_0200\
├── db\kb.dump
├── files\data.tar.gz
├── env\env.txt
└── manifest.txt
```

`manifest.txt` 里记录了镜像版本、alembic 版本、`kb_chunks_app` 行数、每个文件的 sha256 —— **恢复前先看它**，能确认“这是哪一版、有没有数据、文件有没有坏”。

---

## 四、定时执行

**Windows（任务计划）**

```powershell
schtasks /Create /TN "demo-backup" /SC DAILY /ST 02:00 `
  /TR "powershell -NoProfile -ExecutionPolicy Bypass -File E:\python\PythonProject\demo\scripts\backup\backup.ps1" `
  /RU $env:USERNAME
```

**Linux 服务器（cron）**

```
0 2 * * * cd /opt/demo && ./scripts/backup/backup.sh >> /var/log/demo-backup.log 2>&1
```

> 服务器上把 `.ps1` 换成 `.sh` 版本（逻辑一一对应）。

**关键：失败必须能被发现。** 备份脚本失败会返回非 0，让任务计划/监控把它当故障处理；否则又是一次静默失败。

---

## 五、恢复（演练时也照这个走）

### 1. 数据库

```powershell
docker cp .\2026-12-05_0200\db\kb.dump pgvector-learn:/tmp/kb.dump
docker exec pgvector-learn pg_restore -U postgres -d kb --no-owner --clean /tmp/kb.dump
```

如果是纯 SQL 格式，则用 `psql -f`。

### 2. 文件

```powershell
docker run --rm -v "${PWD}\data:/dst" -v "${PWD}\..\backups\demo\2026-12-05_0200\files:/src:ro" alpine `
  sh -c "tar xzf /src/data.tar.gz -C /dst"
```

### 3. 配置

把 `env.txt` 复制回项目根目录并改名为 `.env`。

### 4. 验证（这一步不能省）

```powershell
docker compose up -d
docker compose ps
docker exec kb-app python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/ready').read())"
docker exec pgvector-learn psql -U postgres -d kb -c "select count(*) from kb_chunks_app;"
```

四项都过才算恢复成功：容器健康、`/ready` 三真、行数与 `manifest.txt` 一致。

---

## 六、恢复演练（每月一次）

**没演练过的备份等于没有备份。** 演练步骤：

1. 起一个**临时空库**（不同端口），不要动生产库
2. 用最近的备份恢复进去
3. 对比 `manifest.txt` 里的行数
4. 记录：备份大小、恢复耗时、是否报错
5. 删掉临时库

```
RPO 记录：最近一次可恢复的备份时间
RTO 记录：从开始恢复到服务可用耗时
```

---

## 七、探活（Uptime Kuma）

```powershell
docker compose --profile monitor up -d
```

浏览器打开 `http://127.0.0.1:3001`，新建监控项：

| 项 | 值 |
|---|---|
| Monitor Type | HTTP(s) |
| URL | `http://host.docker.internal:8000/ready` |
| Heartbeat Interval | 60s |
| Retries | 3 |
| Timeout | 5s |
| 通知 | 邮件 / 企业微信 / Telegram（至少两种） |

**为什么用 `host.docker.internal`**：探测器在容器里，`127.0.0.1` 指它自己。

**为什么探 `/ready` 而不是 `/health`**：前者会检查 Redis 和 Postgres，后者永远返回 200。

### 它的盲区

Kuma 和 app 在同一台机器：

| 故障 | Kuma 能发现吗 |
|---|---|
| app 崩了 / `/ready` 503 | ✅ |
| 容器退出 | ✅ |
| 整机重启 / Docker 挂掉 | ❌ 探测器一起挂，没有告警 |

**所以生产环境还要一条“机器外”探活**（云拨测或另一台机器上的探测器）。

---

## 八、检查清单

- [ ] `backup.ps1` 手动跑通，产物齐全
- [ ] `manifest.txt` 有版本号、行数、sha256
- [ ] 定时任务已注册，且能看到下次执行时间
- [ ] 演练过一次恢复，行数对得上
- [ ] 备份目录在项目外，最好另一块盘
- [ ] `env.txt` 异地存放前已加密
- [ ] Uptime Kuma 能收到“故意停掉 app”的告警
- [ ] 知道 Kuma 的盲区，并规划了机器外探活
