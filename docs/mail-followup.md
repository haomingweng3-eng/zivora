# 桌面邮件跟进

本机单用户桌面版也可在相同 OPENMUSE_DATA_DIR 下运行 `python3 scripts/connect_mail.py`。终端会交互读取服务商主机、账号和应用专用密码，先验证 TLS 登录及只读打开 INBOX，再将凭据以仅本人可读的文件存放在 ~/.zivora/mail-credentials/。重启服务生效。删除数据目录下的 mailbox.json 并重启即可解除连接，另需在服务商撤销专用密码。应用内设置可以停止单个线程。

在单用户本机服务启动前设置环境变量。默认关闭。只为指定的本地用户启用，勿用于共享演示服务。

- 设置 ZIVORA_DESKTOP=1 和 ZIVORA_MAIL_USER_ID 为本地账号的数字 ID。
- 本地收件箱使用 ZIVORA_MAILDIR 指向现有 Maildir。也可配置 ZIVORA_IMAP_HOST、ZIVORA_IMAP_USER 和 ZIVORA_IMAP_PASSWORD_FILE。密码文件放在仓库、工作区和同步目录之外，仅当前用户可读，使用提供方允许的专用密码。两种来源只选一个。
- 启动 bash scripts/start_local.sh。请助手持续跟进指定主题并描述解决条件。确认线程和目标后开始检查，在原对话可要求列出或停止跟进。

IMAP 仅支持 TLS 上的账号密码登录，查找主题限收件箱最近 100 封。跟踪依据 Message-ID、References 和 In-Reply-To，缺少引用或另起主题可能无法匹配。服务在线时每两分钟检查 IMAP，本地目录每 15 秒检查一次。停止服务期间不运行。

候选邮件的主题、发件人和日期会交给当前模型。授权后，所选线程的新正文和上次进展会送给模型分析，可能产生推理费用。每批最多六封，每封最多 6000 字符。请勿接入含敏感内容的邮箱。仅在对话里生成文字草稿，无发信权限。模型可能误判是否解决，可重新发起跟进。
