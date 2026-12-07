"""地区变体演示数据集（种子、协议夹具、端到端验证共用的单一事实源）。

题目固定量级：地区样例产品页 ``region`` 上共 100 个键；
基础语言 zh-CN 有全部 100 条当前译文；三个地区 zh-TW / zh-HK / zh-SG
各有 10 条明确地区覆盖（GLOSSARY），其余 90 键未覆盖、继承基础译文。

- 10 个术语键：四个语言列均为人工 curated 的地区用词；
- 80 个常用界面短语（动作/导航/状态/表单各 20）：只有基础译文；
- 10 个模板键：含具名占位符与单复数，供来源预览与样例产品真实渲染。
"""

from __future__ import annotations

from typing import Any

REGION_PAGE_CODE = "region"
REGION_PAGE_NAME = "地区变体样例产品"
REGION_PAGE_CONTEXT = "region-page"
REGION_PAGE_DESC = "用于地区语言变体管理的样例产品：100 键，三地区各 10 条特有覆盖"

BASE_CODE = "zh-CN"
BASE_NAME = "简体中文（中国大陆·基础语言）"

# (code, 显示名, 排序)
REGIONS: list[tuple[str, str, int]] = [
    ("zh-TW", "繁體中文（台灣）", 1),
    ("zh-HK", "繁體中文（香港）", 2),
    ("zh-SG", "简体中文（新加坡）", 3),
]

# 10 个地区特译术语：(键, 英文原文, 基础 zh-CN, {地区码: 地区译文})
GLOSSARY: list[tuple[str, str, str, dict[str, str]]] = [
    ("rv.glossary.01", "Save", "保存", {"zh-TW": "儲存", "zh-HK": "儲存", "zh-SG": "储存"}),
    ("rv.glossary.02", "Software", "软件", {"zh-TW": "軟體", "zh-HK": "軟件", "zh-SG": "软体"}),
    ("rv.glossary.03", "Mouse", "鼠标", {"zh-TW": "滑鼠", "zh-HK": "滑鼠", "zh-SG": "滑鼠"}),
    ("rv.glossary.04", "Screen", "屏幕", {"zh-TW": "螢幕", "zh-HK": "熒幕", "zh-SG": "荧幕"}),
    ("rv.glossary.05", "Printer", "打印机", {"zh-TW": "印表機", "zh-HK": "打印機", "zh-SG": "印表机"}),
    ("rv.glossary.06", "File", "文件", {"zh-TW": "檔案", "zh-HK": "檔案", "zh-SG": "档案"}),
    ("rv.glossary.07", "Settings", "设置", {"zh-TW": "設定", "zh-HK": "設定", "zh-SG": "设定"}),
    ("rv.glossary.08", "Logout", "退出登录", {"zh-TW": "登出", "zh-HK": "登出", "zh-SG": "登出"}),
    ("rv.glossary.09", "Email", "电子邮件", {"zh-TW": "電子郵件", "zh-HK": "電郵", "zh-SG": "电邮"}),
    ("rv.glossary.10", "Desktop computer", "台式电脑",
     {"zh-TW": "桌上型電腦", "zh-HK": "桌上電腦", "zh-SG": "桌上型电脑"}),
]

# 80 个无地区覆盖的共享短语：(键, 英文原文, 基础译文)
PHRASE_GROUPS: list[tuple[str, str, list[tuple[str, str]]]] = [
    (
        "rv.action",
        "动作按钮",
        [
            ("Open", "打开"), ("Close", "关闭"), ("Edit", "编辑"), ("Delete", "删除"),
            ("Confirm", "确认"), ("Cancel", "取消"), ("Apply", "应用"), ("Refresh", "刷新"),
            ("Search", "搜索"), ("Filter", "筛选"), ("Sort", "排序"), ("Export", "导出"),
            ("Import", "导入"), ("Upload", "上传"), ("Download", "下载"), ("Share", "分享"),
            ("Copy", "复制"), ("Paste", "粘贴"), ("Undo", "撤销"), ("Redo", "重做"),
        ],
    ),
    (
        "rv.nav",
        "导航栏目",
        [
            ("Home", "首页"), ("Dashboard", "仪表盘"), ("Projects", "项目"), ("Documents", "文档"),
            ("Reports", "报表"), ("Calendar", "日历"), ("Messages", "消息"), ("Notifications", "通知"),
            ("Profile", "个人资料"), ("Account", "账户"), ("Security", "安全"), ("Privacy", "隐私"),
            ("Billing", "账单"), ("Subscription", "订阅"), ("Team", "团队"), ("Members", "成员"),
            ("Roles", "角色"), ("Permissions", "权限"), ("Audit logs", "审计日志"), ("Help", "帮助"),
        ],
    ),
    (
        "rv.status",
        "状态提示",
        [
            ("Loading…", "加载中…"), ("Saving…", "正在保存…"), ("Saved successfully", "保存成功"),
            ("Changes discarded", "已放弃更改"), ("Are you sure?", "确定要继续吗？"),
            ("This action cannot be undone", "此操作无法撤销"), ("Network error", "网络错误"),
            ("Please try again later", "请稍后重试"), ("No results found", "未找到结果"),
            ("Search results", "搜索结果"), ("Item created", "已创建条目"),
            ("Item updated", "已更新条目"), ("Item deleted", "已删除条目"),
            ("Upload complete", "上传完成"), ("Download started", "开始下载"),
            ("Connection lost", "连接已断开"), ("Reconnecting…", "正在重新连接…"),
            ("Session expired", "会话已过期"), ("Please sign in again", "请重新登录"),
            ("Welcome back", "欢迎回来"),
        ],
    ),
    (
        "rv.form",
        "表单字段",
        [
            ("Name", "姓名"), ("Email", "电子邮箱"), ("Password", "密码"),
            ("Confirm password", "确认密码"), ("Phone number", "手机号码"), ("Address", "地址"),
            ("City", "城市"), ("Country or region", "国家/地区"), ("ZIP code", "邮政编码"),
            ("Required field", "必填项"), ("Invalid email", "邮箱格式不正确"),
            ("Password too short", "密码长度过短"), ("Submit", "提交"), ("Reset", "重置"),
            ("Save changes", "保存更改"), ("Cancel changes", "取消更改"), ("Next", "下一步"),
            ("Previous", "上一步"), ("Finish", "完成"), ("Skip", "跳过"),
        ],
    ),
]

# 10 个模板键：(键, 描述, 示例数据, 原文模板, 基础译文模板)
TEMPLATE_KEYS: list[tuple[str, str, dict[str, Any], Any, Any]] = [
    ("rv.tpl.welcome", "欢迎语，含 {name}", {"name": "Ada"}, "Welcome, {name}", "欢迎，{name}"),
    (
        "rv.tpl.unread",
        "未读消息复数，countVar=count，含 {name}",
        {"count": 3, "name": "Ada"},
        {"countVar": "count", "one": "You have 1 unread message, {name}",
         "other": "You have {count} unread messages, {name}"},
        {"countVar": "count", "one": "你有 1 条未读消息，{name}",
         "other": "你有 {count} 条未读消息，{name}"},
    ),
    (
        "rv.tpl.files",
        "文件夹内文件数复数，含 {folder}",
        {"count": 5, "folder": "文档"},
        {"countVar": "count", "one": "You have 1 file in {folder}",
         "other": "You have {count} files in {folder}"},
        {"countVar": "count", "one": "{folder} 中有 1 个文件",
         "other": "{folder} 中有 {count} 个文件"},
    ),
    ("rv.tpl.total", "合计金额，含 {amount}", {"amount": "¥128.00"}, "Total: {amount}", "合计：{amount}"),
    ("rv.tpl.mention", "提及通知，含 {name}/{channel}", {"name": "林夏", "channel": "产品群"},
     "{name} mentioned you in {channel}", "{name} 在 {channel} 中提到了你"),
    (
        "rv.tpl.downloads",
        "下载完成复数",
        {"count": 2},
        {"countVar": "count", "one": "1 download completed", "other": "{count} downloads completed"},
        {"countVar": "count", "one": "已完成 1 次下载", "other": "已完成 {count} 次下载"},
    ),
    ("rv.tpl.page", "分页，含 {page}/{total}", {"page": 2, "total": 10},
     "Page {page} of {total}", "第 {page} 页，共 {total} 页"),
    ("rv.tpl.code", "验证码，含 {code}", {"code": "482910"},
     "Your verification code is {code}", "你的验证码是 {code}"),
    ("rv.tpl.date", "更新时间，含 {date}", {"date": "2026-12-07"},
     "Updated on {date}", "更新于 {date}"),
    ("rv.tpl.invite", "邀请加入工作区，含 {name}/{workspace}",
     {"name": "PM", "workspace": "本地化项目"},
     "{name} invited you to {workspace}", "{name} 邀请你加入 {workspace}"),
]


def build_dataset() -> list[dict[str, Any]]:
    """返回按 key 排序的 100 个键规格：

    {key, description, sample_data, source, base_template, region_texts: {region: text}}
    """
    rows: list[dict[str, Any]] = []
    for key, source, base, region_texts in GLOSSARY:
        rows.append(
            {
                "key": key,
                "description": f"地区术语 {key}（{source}）：三地区各有明确用词",
                "sample_data": {},
                "source": source,
                "base_template": base,
                "region_texts": dict(region_texts),
            }
        )
    for prefix, group_desc, pairs in PHRASE_GROUPS:
        for i, (source, base) in enumerate(pairs, start=1):
            rows.append(
                {
                    "key": f"{prefix}.{i:02d}",
                    "description": f"{group_desc}第 {i} 条（共享基础译法）",
                    "sample_data": {},
                    "source": source,
                    "base_template": base,
                    "region_texts": {},
                }
            )
    for key, desc, sample, source, base in TEMPLATE_KEYS:
        rows.append(
            {
                "key": key,
                "description": desc,
                "sample_data": sample,
                "source": source,
                "base_template": base,
                "region_texts": {},
            }
        )
    rows.sort(key=lambda r: r["key"])
    assert len(rows) == 100, f"地区数据集必须恰好 100 键，实际 {len(rows)}"
    glossary_keys = [g[0] for g in GLOSSARY]
    assert len(glossary_keys) == 10
    for code, _, _ in REGIONS:
        assert all(code in g[3] for g in GLOSSARY), f"地区 {code} 必须有 10 条覆盖"
    return rows


DATASET: list[dict[str, Any]] = build_dataset()
GLOSSARY_KEYS: list[str] = [g[0] for g in GLOSSARY]
REGION_CODES: list[str] = [code for code, _, _ in REGIONS]
