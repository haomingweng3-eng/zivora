"""Connect a desktop IMAP inbox without putting credentials in argv or chat."""
import getpass
import imaplib
import json
import os
import sqlite3
import ssl
import tempfile
from pathlib import Path


def main():
    directory = Path(os.getenv("OPENMUSE_DATA_DIR", "~/.zivora/local")).expanduser()
    db = sqlite3.connect((directory/"openmuse.db").resolve().as_uri()+"?mode=ro", uri=True)
    user = db.execute("SELECT id FROM users WHERE email=?", ("local@example.test",)).fetchone()
    if not user:
        raise SystemExit("请先启动本机桌面版。")
    host = input("邮箱服务商的 IMAP 主机名（TLS 993） ").strip()
    login = input("邮箱账号 ").strip()
    password = getpass.getpass("邮箱专用授权码（仅保存在本机，不会显示） ")
    with imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context(), timeout=15) as client:
        client.login(login,password)
        if client.select("INBOX", readonly=True)[0] != "OK":
            raise SystemExit("无法只读打开收件箱。")
    private = Path.home()/".zivora"/"mail-credentials"
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",dir=private,delete=False) as secret:
        secret.write(password)
    config = dict(MAIL_USER_ID=user[0],IMAP_HOST=host,IMAP_USER=login,IMAP_PASSWORD_FILE=secret.name)
    with tempfile.NamedTemporaryFile(mode="w",dir=directory,delete=False) as file:
        json.dump(config,file)
    os.replace(file.name,directory/"mailbox.json")
    print("已验证只读连接，未读取正文。重启桌面服务后，在个人对话中指定邮件主题并确认跟进。")


if __name__ == "__main__":
    main()
