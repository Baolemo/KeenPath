"""P3-B 合规文档：用户协议、隐私政策、未成年人保护与监护人须知。

- 文档内容必须与实际功能一致：只描述真实收集的信息与真实提供的功能，
  不写入「已备案」「已通过等保」「已接入微信支付」等未完成事项。
- 联系方式占位 {contact}：展示时由系统设置 contact_info 替换；为空时显示「待运营方填写」。
- 版本升级（LEGAL_VERSION 变更）后，学生需重新同意（user_consents 按 (user, doc, version) 记录）。
"""
from __future__ import annotations

from typing import Any

LEGAL_VERSION = "2026-12-28"
LEGAL_UPDATED_AT = "2026-12-28"
CONTACT_PLACEHOLDER = "待运营方填写（上线前由运营方在系统设置中配置）"

LEGAL_DOCS: dict[str, dict[str, Any]] = {
    "terms": {
        "type": "terms",
        "title": "用户协议",
        "summary": "服务内容、会员与付费、行为规范",
        "sections": [
            {
                "heading": "一、协议的接受",
                "body": "你在登录或使用「小橘练习」（以下简称「本服务」）前，请仔细阅读本协议与《隐私政策》。勾选同意或实际使用本服务，即表示你已理解并接受本协议的全部内容。如果你不同意，请点击「退出登录」，本服务不会创建你的账号。",
            },
            {
                "heading": "二、服务内容",
                "body": "本服务面向初中学生提供四选一刷题练习，包括：按年级、学科与知识点组卷练习，答题判分与解析，错题本、收藏与知识点速记，练习会话与学习统计，以及意见反馈与题目纠错。以上功能均在本应用内完成，不需要你提供手机号。",
            },
            {
                "heading": "三、账号与登录",
                "body": "学生账号通过微信登录创建（H5 网页或微信小程序），同一微信账号对应同一学生账号，用户名为系统随机分配（可修改）。管理员账号由运营方在管理后台创建，与学生账号互不通用。你应妥善保管微信账号；账号被盗用产生的损失由你自行承担，可联系运营方处理。",
            },
            {
                "heading": "四、会员与付费",
                "body": "本服务提供月卡、季卡、年卡等会员套餐，权益以购买页展示为准。当前版本为测试版：支付为测试模式，不会产生真实扣款；正式接入微信支付前不会向你收费。一旦开通真实支付，会按页面标示的价格明码收费，退款规则以订单页与公示说明为准。",
            },
            {
                "heading": "五、行为规范",
                "body": "你承诺不利用本服务从事以下行为：提交违法违规或侵犯他人权益的反馈内容；以技术手段批量抓取、破坏或干扰本服务；将账号出售、出租给他人使用。违反上述规范的，运营方有权暂停或终止向你提供服务。",
            },
            {
                "heading": "六、服务的变更与中断",
                "body": "因系统维护、升级或不可抗力，本服务可能临时中断或调整。重要变更会通过站点公告等方式告知。测试版功能可能随迭代调整，学习数据会按《隐私政策》所述方式保存。",
            },
            {
                "heading": "七、协议的变更与生效",
                "body": f"本协议版本 {LEGAL_VERSION}，自 {LEGAL_UPDATED_AT} 起生效。内容如有修订，会更新版本号并提示你重新阅读同意；你继续使用即视为接受修订后的协议。",
            },
        ],
    },
    "privacy": {
        "type": "privacy",
        "title": "隐私政策",
        "summary": "收集哪些信息、如何使用与保存",
        "sections": [
            {
                "heading": "一、我们收集哪些信息",
                "body": "登录标识：微信登录返回的 openid / unionid 与头像地址；站内用户名。学习记录：答题记录、错题、收藏、速记笔记、练习会话与结果。会员与订单：订单号、套餐、金额、支付状态、权益到期时间。反馈内容与你主动填写的关联题号。设备与日志：IP 地址、访问时间与操作日志，仅用于安全与故障排查。",
            },
            {
                "heading": "二、我们不收集什么",
                "body": "我们不会收集你的手机号，不会收集微信昵称，也不会获取你的通讯录、位置或相册权限。管理员账号的手机号仅用于管理员本人登录，不向学生端展示（列表中脱敏显示）。",
            },
            {
                "heading": "三、我们如何使用信息",
                "body": "用于提供刷题练习、保存学习进度与统计、发放会员权益、处理反馈与题目纠错、保障账号与系统安全（登录限流与失败锁定）。我们不会将你的个人信息用于广告推送。",
            },
            {
                "heading": "四、信息的存储与期限",
                "body": "信息存储于中华人民共和国境内的服务器。学习记录保存到你注销账号为止；订单与支付记录按法律法规要求保存（注销后仅保留去标识交易记录）；访问日志保存不少于 6 个月。",
            },
            {
                "heading": "五、共享与委托处理",
                "body": "仅在必要范围内与微信登录、支付服务及云服务 / AI 解析服务共享必要内容（如登录换取身份标识、AI 解析仅发送题目年级、学科、题干与选项）；不向任何第三方出售你的个人信息。",
            },
            {
                "heading": "六、你的权利",
                "body": "你可以在「我的 → 账号与数据」：导出个人数据（JSON，不含密码与微信标识）、申请注销账号（7 天冷静期内可撤销）、查看同意记录，也可以撤回同意。注销完成后，你的学习数据与同意记录将被删除，账号匿名化处理。",
            },
            {
                "heading": "七、未成年人保护",
                "body": "本服务面向初中学生。不满 14 周岁的未成年人使用本服务前，应取得监护人的同意；监护人可通过下方联系方式行使查询、删除与注销权利。详见《未成年人保护与监护人须知》。",
            },
            {
                "heading": "八、联系我们",
                "body": "联系方式：{contact}",
            },
        ],
    },
    "minor": {
        "type": "minor",
        "title": "未成年人保护与监护人须知",
        "summary": "不满 14 周岁需监护人同意",
        "sections": [
            {
                "heading": "一、适用对象",
                "body": "本服务面向初中学生（约 12–15 周岁），属于未成年人常用的教育类产品。不满 14 周岁的未成年人使用本服务前，应当由监护人阅读并同意本须知与《隐私政策》。",
            },
            {
                "heading": "二、我们为未成年人做的设计",
                "body": "登录不收集手机号与微信昵称；不设陌生人社交与外部链接跳转；答题内容为初中学科题目；学习数据仅用于本人学习统计与错题复习。产品内不展示商业广告。",
            },
            {
                "heading": "三、监护人的权利",
                "body": "监护人可以：要求查询未成年人的学习数据；导出或更正数据；申请注销账号（7 天冷静期内可撤销，到期删除学习数据并匿名化账号）；通过「我的 → 账号与数据」操作，或通过下方联系方式联系我们。",
            },
            {
                "heading": "四、付费提醒",
                "body": "当前为测试版，支付为测试模式，不会产生真实扣款。正式开通会员付费后，建议监护人为未成年人的付费行为设置支付限制；如未成年人未经监护人同意发生付费，可按平台规则申请退款。",
            },
            {
                "heading": "五、联系我们",
                "body": "联系方式：{contact}",
            },
        ],
    },
}


def legal_doc_types() -> list[str]:
    return list(LEGAL_DOCS.keys())


def _with_contact(body: str, contact: str) -> str:
    return body.replace("{contact}", contact or CONTACT_PLACEHOLDER)


def legal_docs_list(contact: str = "") -> dict[str, Any]:
    return {
        "version": LEGAL_VERSION,
        "contact": contact or CONTACT_PLACEHOLDER,
        "docs": [
            {
                "type": doc["type"],
                "title": doc["title"],
                "version": LEGAL_VERSION,
                "updatedAt": LEGAL_UPDATED_AT,
                "summary": doc["summary"],
            }
            for doc in LEGAL_DOCS.values()
        ],
    }


def legal_doc_detail(doc_type: str, contact: str = "") -> dict[str, Any] | None:
    doc = LEGAL_DOCS.get(doc_type)
    if doc is None:
        return None
    return {
        "type": doc["type"],
        "title": doc["title"],
        "version": LEGAL_VERSION,
        "updatedAt": LEGAL_UPDATED_AT,
        "summary": doc["summary"],
        "contact": contact or CONTACT_PLACEHOLDER,
        "sections": [
            {"heading": sec["heading"], "body": _with_contact(sec["body"], contact)}
            for sec in doc["sections"]
        ],
    }
