#!/usr/bin/env python3
"""VPS.Taxi LA Premium ($3 / $5) stock monitor with SMTP email notifications."""

from __future__ import annotations

import argparse
import html
import json
import os
import smtplib
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_URL = "https://my.vps.taxi/order/main/packages/vps/?group_id=4"
DEFAULT_TARGETS = ["LA 512M", "LA 1G"]
DEFAULT_TO_EMAIL = "cwx777777@outlook.com"
DEFAULT_STATE_FILE = "state.json"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
BEIJING_TZ = timezone(timedelta(hours=8))


@dataclass
class PlanStatus:
    name: str
    price: str
    stock_text: str
    in_stock: bool
    order_url: Optional[str]


class VpsTaxiPlanParser(HTMLParser):
    """Parse <li class="vt-plan ..."> blocks from the VPS.Taxi order page."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.plans: List[PlanStatus] = []

        self._in_plan = False
        self._li_depth = 0
        self._has_is_out = False

        self._in_h2 = False
        self._h2_parts: List[str] = []

        self._in_stock = False
        self._stock_parts: List[str] = []
        self._stock_is_out = False

        self._in_price = False
        self._price_parts: List[str] = []

        self._in_go = False
        self._go_depth = 0
        self._order_url: Optional[str] = None

    @staticmethod
    def _class_tokens(attrs: List[tuple[str, Optional[str]]]) -> set[str]:
        for key, value in attrs:
            if key == "class" and value:
                return set(value.split())
        return set()

    @staticmethod
    def _get_attr(attrs: List[tuple[str, Optional[str]]], name: str) -> Optional[str]:
        for key, value in attrs:
            if key == name:
                return value
        return None

    def handle_starttag(self, tag: str, attrs: List[tuple[str, Optional[str]]]) -> None:
        classes = self._class_tokens(attrs)

        if tag == "li":
            if self._in_plan:
                self._li_depth += 1
            elif "vt-plan" in classes:
                self._in_plan = True
                self._li_depth = 1
                self._has_is_out = "is-out" in classes
                self._h2_parts = []
                self._stock_parts = []
                self._stock_is_out = False
                self._price_parts = []
                self._in_go = False
                self._go_depth = 0
                self._order_url = None
            return

        if not self._in_plan:
            return

        if tag == "h2":
            self._in_h2 = True
        elif tag == "span" and "vt-stock" in classes:
            self._in_stock = True
            if "vt-stock-out" in classes:
                self._stock_is_out = True
        elif tag == "p" and "vt-plan-price" in classes:
            self._in_price = True
        elif tag == "div":
            if self._in_go:
                self._go_depth += 1
            elif "vt-plan-go" in classes:
                self._in_go = True
                self._go_depth = 1
        elif tag == "a" and self._in_go:
            href = self._get_attr(attrs, "href")
            if href:
                self._order_url = urllib.parse.urljoin(self.base_url, html.unescape(href))

    def handle_endtag(self, tag: str) -> None:
        if not self._in_plan:
            return

        if tag == "h2":
            self._in_h2 = False
        elif tag == "span" and self._in_stock:
            self._in_stock = False
        elif tag == "p" and self._in_price:
            self._in_price = False
        elif tag == "div" and self._in_go:
            self._go_depth -= 1
            if self._go_depth <= 0:
                self._in_go = False
                self._go_depth = 0
        elif tag == "li":
            self._li_depth -= 1
            if self._li_depth <= 0:
                name = " ".join("".join(self._h2_parts).split())
                price = "".join("".join(self._price_parts).split())
                stock_text = " ".join("".join(self._stock_parts).split())
                in_stock = (
                    (not self._has_is_out)
                    and (not self._stock_is_out)
                    and (self._order_url is not None)
                )
                if name:
                    self.plans.append(
                        PlanStatus(
                            name=name,
                            price=price,
                            stock_text=stock_text or ("In stock" if in_stock else "Sold out"),
                            in_stock=in_stock,
                            order_url=self._order_url,
                        )
                    )
                self._in_plan = False
                self._li_depth = 0

    def handle_data(self, data: str) -> None:
        if not self._in_plan:
            return
        if self._in_h2:
            self._h2_parts.append(data)
        if self._in_stock:
            self._stock_parts.append(data)
        if self._in_price:
            self._price_parts.append(data)


def fetch_html(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def parse_plans(page_html: str, base_url: str = DEFAULT_URL) -> List[PlanStatus]:
    parser = VpsTaxiPlanParser(base_url)
    parser.feed(page_html)
    parser.close()
    return parser.plans


def load_state(path: Path) -> Dict[str, dict]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(path: Path, state: Dict[str, dict]) -> None:
    path.write_text(
        json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def detect_restocked(
    plans: List[PlanStatus],
    targets: List[str],
    prev_state: Dict[str, dict],
) -> tuple[List[PlanStatus], Dict[str, dict], bool]:
    """Return (newly_restocked_plans, next_state, state_changed)."""
    plan_map = {p.name.lower(): p for p in plans}
    target_set = [t.strip() for t in targets if t.strip()]

    missing = [t for t in target_set if t.lower() not in plan_map]
    if missing:
        found_names = [p.name for p in plans]
        raise RuntimeError(
            f"未在页面中找到目标套餐 {missing}（当前解析到的套餐: {found_names}），"
            "请检查页面 URL 或 HTML 结构是否变化。"
        )

    restocked: List[PlanStatus] = []
    next_state: Dict[str, dict] = {}
    state_changed = False

    for target in target_set:
        plan = plan_map[target.lower()]
        prev_entry = prev_state.get(plan.name, {})
        was_in_stock = bool(prev_entry.get("in_stock", False))

        if plan.in_stock and not was_in_stock:
            restocked.append(plan)

        new_entry = {
            "in_stock": plan.in_stock,
            "price": plan.price,
            "stock_text": plan.stock_text,
            "order_url": plan.order_url,
        }
        next_state[plan.name] = new_entry
        if prev_entry != new_entry:
            state_changed = True

    if set(prev_state.keys()) != set(next_state.keys()):
        state_changed = True

    return restocked, next_state, state_changed


def build_email_message(
    to_email: str,
    from_email: str,
    restocked: List[PlanStatus],
    page_url: str,
    is_test: bool = False,
) -> EmailMessage:
    now_str = datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S CST")
    msg = EmailMessage()
    msg["From"] = from_email
    msg["To"] = to_email

    if is_test:
        msg["Subject"] = "[VPS.Taxi 监控测试] 邮件通知配置成功"
        body = (
            f"这是一封测试邮件，说明 VPS.Taxi 云端补货监控的 SMTP 发信配置已经正常工作。\n\n"
            f"监控页面：{page_url}\n"
            f"测试时间：{now_str}\n"
        )
        msg.set_content(body)
        return msg

    names = " / ".join(f"{p.name} ({p.price})" for p in restocked)
    msg["Subject"] = f"[VPS.Taxi 补货提醒] {names} 有货啦！"

    lines = [
        "检测到你关注的 VPS.Taxi 洛杉矶 Premium 套餐已补货：",
        "",
    ]
    for p in restocked:
        lines.append(f"- 套餐：{p.name}")
        lines.append(f"  价格：{p.price}")
        lines.append(f"  库存状态：{p.stock_text}")
        lines.append(f"  直达下单：{p.order_url or page_url}")
        lines.append("")
    lines.append(f"选购总页：{page_url}")
    lines.append(f"检测时间：{now_str}")
    msg.set_content("\n".join(lines))
    return msg


def send_smtp_email(msg: EmailMessage) -> None:
    host = os.environ.get("SMTP_HOST", "").strip()
    port_raw = os.environ.get("SMTP_PORT", "465").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    security = os.environ.get("SMTP_SECURITY", "").strip().lower()

    if not all([host, port_raw, user, password]):
        raise RuntimeError(
            "缺少 SMTP 配置，请设置环境变量：SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS"
        )

    port = int(port_raw)
    use_ssl = security == "ssl" or (not security and port == 465)

    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            server.send_message(msg)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Monitor VPS.Taxi stock and email on restock.")
    parser.add_argument("--url", default=os.environ.get("MONITOR_URL", DEFAULT_URL))
    parser.add_argument(
        "--targets",
        default=os.environ.get("TARGET_PLANS", ",".join(DEFAULT_TARGETS)),
        help="Comma-separated target plan names (default: LA 512M,LA 1G)",
    )
    parser.add_argument("--to-email", default=os.environ.get("TO_EMAIL", DEFAULT_TO_EMAIL))
    parser.add_argument("--state-file", default=os.environ.get("STATE_FILE", DEFAULT_STATE_FILE))
    parser.add_argument("--html-file", help="Read HTML from a local file instead of fetching URL")
    parser.add_argument("--test-email", action="store_true", help="Send a test email immediately")
    parser.add_argument("--dry-run", action="store_true", help="Check stock without sending email or writing state")
    args = parser.parse_args(argv)

    from_email = os.environ.get("SMTP_FROM", "").strip() or os.environ.get("SMTP_USER", "").strip()

    if args.test_email:
        if not from_email:
            print("ERROR: 发送测试邮件需要设置 SMTP_USER（或 SMTP_FROM）。", file=sys.stderr)
            return 1
        msg = build_email_message(args.to_email, from_email, [], args.url, is_test=True)
        send_smtp_email(msg)
        print(f"测试邮件已发送到 {args.to_email}")
        return 0

    if args.html_file:
        page_html = Path(args.html_file).read_text(encoding="utf-8", errors="replace")
    else:
        try:
            page_html = fetch_html(args.url)
        except urllib.error.URLError as exc:
            print(f"ERROR: 抓取页面失败: {exc}", file=sys.stderr)
            return 1

    plans = parse_plans(page_html, base_url=args.url)
    if not plans:
        print("ERROR: 未解析到任何套餐，请检查页面是否变更或被拦截。", file=sys.stderr)
        return 1

    print("当前页面所有套餐状态：")
    for p in plans:
        status_label = "有货" if p.in_stock else "售罄"
        print(f"  - {p.name:10s} | {p.price:10s} | {status_label} ({p.stock_text})")

    targets = [t.strip() for t in args.targets.split(",") if t.strip()]
    state_path = Path(args.state_file)
    prev_state = load_state(state_path)

    restocked, next_state, state_changed = detect_restocked(plans, targets, prev_state)

    if restocked:
        print(f"\n检测到补货：{[p.name for p in restocked]}")
        if args.dry_run:
            print("[dry-run] 跳过发送邮件和写入状态文件。")
        else:
            if not from_email:
                print("ERROR: 缺少 SMTP_USER/SMTP_FROM，无法发信。", file=sys.stderr)
                return 1
            msg = build_email_message(args.to_email, from_email, restocked, args.url)
            send_smtp_email(msg)
            print(f"补货提醒邮件已发送到 {args.to_email}")
    else:
        print("\n目标套餐暂无新补货，不发送邮件。")

    if state_changed and not args.dry_run:
        save_state(state_path, next_state)
        print(f"状态已更新至 {state_path}: {json.dumps(next_state, ensure_ascii=False)}")
    elif not state_changed:
        print("状态无变化，无需更新状态文件。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
