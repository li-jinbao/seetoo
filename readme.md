<h1 align="center">你也看看</h1>

<p align="center">读取 Windows 电脑微信本地库，查看聊天并导出 CSV，txt，html。</p>

<p align="center">
基于 <a href="https://github.com/LC044/WeChatMsg">LC044/WeChatMsg（留痕）</a> 的二开版本，协议 <a href="LICENSE">GPL-3.0</a>。
</p>

作者：下雨天适合去看海

## 功能

- 解密电脑微信 3.x / 4.x 本地数据库（需管理员运行）
- 在「聊天」页浏览会话（文本、系统消息；4.x 图片目前为占位）
- 导出 CSV（当前会话 / 全部会话 / 联系人）
- 命令行：`python export_csv.py`

尚未完善：4.x 图片/视频原文件、统计信息、情感分析、年度报告。

## 它读什么、不读什么

本程序只读**电脑微信平时正在用的本地数据库**（加密的 `.db`）：

| 微信版本 | 进程 | 要选的账号目录 |
| --- | --- | --- |
| 4.x | `Weixin.exe` | 含 `db_storage` 的 `wxid_xxx` 目录 |
| 3.x | `WeChat.exe` | 含 `Msg` 的 `wxid_xxx` 目录 |

解密成功后，明文副本写到本程序目录：

- `app/DataBase/wx4/`：4.x 解密结果
- `app/DataBase/Msg/`：给「聊天」页用的兼容库

左侧「聊天」和本程序的 CSV，读的都是这份副本。

想看**只存在于手机、电脑微信里还没有的记录**：先在电脑微信里做「从手机迁移聊天记录」，等电脑微信里已经能翻到那些聊天，再来解密。

## 环境

- Windows
- 已登录的电脑微信（3.x 或 4.x）
- Python 3.12+
- **管理员身份**运行（4.x 读密钥需要）

## 安装

```powershell
git clone https://github.com/amtech/tool-WeChatMsg.git
cd tool-WeChatMsg
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 使用

1. 登录电脑微信，并用管理员身份运行：

   ```powershell
   python .\main.py
   ```

2. 打开左侧「工具」，点「获取信息」。成功后「密钥」一行会显示已匹配的库数量，而不是 `None`。微信 4.1.x 可能需要 1～2 分钟。

3. 点「设置微信路径」，选中账号目录（4.x 里面应有 `db_storage`）。常见位置：

   - 新版 4.x: `%USERPROFILE%\Documents\xwechat_files\wxid_xxx`
   - 旧版 3.x：`文档\WeChat Files\wxid_xxx`（目录内有 `Msg`）

   路径可在电脑微信「设置 → 文件管理」里查看。

4. 点「开始解密」。完成后到左侧「聊天」查看。

5. 导出 CSV：打开某个会话，右上角「导出聊天记录」可选当前会话或全部会话。文件一般在 `data/聊天记录/`。

底部状态会显示：`密钥缺少/已获取 · 路径未设置/已设置 · 数据库未解密/已解密`。密钥和路径都齐了才会提示可以开始解密。

密钥一直失败时：确认管理员运行、微信已打开过聊天列表；仍不行则退出微信再登录，登录后立刻点「获取信息」。

### 命令行只导出 CSV

```powershell
# 解密并导出全部会话
python .\export_csv.py

# 已解密过，只导出
python .\export_csv.py --export-only

# 只导出某个会话
python .\export_csv.py --export-only --contact wxid_xxxxxxxx
```

## 界面

- **工具**：获取密钥、设置路径、解密
- **聊天**：会话列表；打开会话后右上角可导出

比起原版，做了页面的精简。

## 常见问题

- 闪退：用管理员身份运行。
- 提示未登录：先打开电脑微信并登录。
- `wxid` 为 `None`：在「设置微信路径」里选带 `wxid_xxx` 的账号目录。
- 解密报错：删掉 `app/DataBase/Msg` 和 `app/DataBase/wx4` 后重试。
- 解密另一个微信号后界面仍是旧数据：需要重新获取信息、设路径并解密。
- 4.x 密钥失败：必须管理员运行；控制台里 Cipher 字符串为 0 多半是权限问题。

## 声明

本项目基于 [LC044/WeChatMsg](https://github.com/LC044/WeChatMsg)，仅用于导出**你自己的**电脑微信本地数据。禁止用于任何非法用途。不能找回已删除的记录，也不会改写微信里的数据。本软件不收费。

