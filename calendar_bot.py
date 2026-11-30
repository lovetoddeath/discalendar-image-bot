import argparse
import calendar
from collections import Counter
from datetime import date, datetime, time as midnight, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from icalendar import Calendar
from PIL import Image, ImageColor, ImageDraw, ImageFont
import recurring_ical_events
import requests

JST = ZoneInfo("Asia/Tokyo")
DAY = timedelta(days=1)
MARKER = "📅 DisCalendar｜月間カレンダー"
EVENT_COLORS = ("COLOR", "X-APPLE-CALENDAR-COLOR", "X-COLOR", "X-DISCALENDAR-COLOR")
CALENDAR_COLORS = ("COLOR", "X-APPLE-CALENDAR-COLOR", "X-WR-CALCOLOR")
PALETTE = ("#A1B8FF", "#81DFC4", "#F5B586", "#ECACE0", "#F2D477", "#99D8F3")
DEMO = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Calendar Image Bot//JP
BEGIN:VEVENT
UID:demo-1
DTSTAMP:20261101T000000Z
DTSTART;VALUE=DATE:20261126
DTEND;VALUE=DATE:20261204
SUMMARY:冬のイベント週間
COLOR:#67D7BE
END:VEVENT
BEGIN:VEVENT
UID:demo-2
DTSTAMP:20261101T000000Z
DTSTART:20261128T110000Z
DTEND:20261128T130000Z
SUMMARY:みんなでゲーム
COLOR:#FFADBC
END:VEVENT
BEGIN:VEVENT
UID:demo-3
DTSTAMP:20261101T000000Z
DTSTART;VALUE=DATE:20261205
DTEND;VALUE=DATE:20261207
SUMMARY:週末の交流会
COLOR:#FFC47F
END:VEVENT
END:VCALENDAR
"""


class AppError(Exception):
    pass


class DiscordError(AppError):
    def __init__(self, status, code):
        super().__init__(f"Discord API エラー (HTTP {status}, code {code})")
        self.code = code


def setting(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise AppError(f"環境変数 {name} を設定してください。")
    return value


def feed():
    url = setting("ICAL_FEED_URL")
    if url.startswith("webcal://"):
        url = "https://" + url.removeprefix("webcal://")
    if urlsplit(url).scheme != "https":
        raise AppError("フィードには HTTPS または webcal の URL が必要です。")
    try:
        with with requests.get(url, headers={"Accept": "text/calendar, */*;q=0.1", "User-Agent": "DisCalendarImageBot/1.0"}, timeout=(10, 30), stream=True, allow_redirects=False) as response: timeout=(10, 30), stream=True, allow_redirects=False) as response:
            if response.status_code != 200:
                raise AppError(f"フィード取得エラー (HTTP {response.status_code})")
            data = bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data) > 16 * 1024 * 1024:
                    raise AppError("フィードが16 MiBを超えています。")
        return Calendar.from_ical(bytes(data))
    except requests.RequestException:
        raise AppError("フィードに接続できませんでした。") from None
    except (ValueError, TypeError):
        raise AppError("フィードをiCalとして読み取れませんでした。") from None


def color(component, properties):
    for key in properties:
        value = component.get(key)
        if value is None:
            continue
        try:
            rgb = ImageColor.getrgb(str(value).strip())
            return "#{:02x}{:02x}{:02x}".format(*rgb[:3]), key
        except ValueError:
            continue
    return None, None


def inspect(source):
    events = source.walk("VEVENT")
    counts = Counter(color(event, EVENT_COLORS)[1] or "色なし・未対応" for event in events)
    print(f"フィード内の予定 {len(events)} 件")
    for key, count in sorted(counts.items()):
        print(f"  {key}  {count} 件")
    print("カレンダー全体の色 " + (color(source, CALENDAR_COLORS)[1] or "なし・未対応"))


def next_month(first):
    return (first.replace(day=28) + timedelta(days=4)).replace(day=1)


def local(value):
    if isinstance(value, datetime):
        return value.astimezone(JST) if value.tzinfo else value.replace(tzinfo=JST)
    return datetime.combine(value, midnight(), JST)


def month_events(source, first, end):
    query = recurring_ical_events.of(source)
    try:
        occurrences = query.between(first - DAY, end + DAY)
    except Exception:
        raise AppError("予定の繰り返し・日時を展開できませんでした。") from None
    events = []
    calendar_color = color(source, CALENDAR_COLORS)[0]
    for event in occurrences:
        if str(event.get("STATUS", "")).upper() == "CANCELLED":
            continue
        start_value = event.decoded("DTSTART")
        start = local(start_value)
        end_value = event.get("DTEND")
        duration = event.get("DURATION")
        timed = isinstance(start_value, datetime)
        finish = start
        if end_value is not None:
            finish = local(end_value.dt)
        elif duration is not None:
            finish = start + duration.dt
        elif not timed:
            finish = start + DAY
        last = (finish - timedelta(microseconds=1)).date() if finish > start else start.date()
        left, right = max(start.date(), first), min(last, end - DAY)
        if left > right:
            continue
        title = " ".join(str(event.get("SUMMARY", "")).split()) or "（無題）"
        selected = color(event, EVENT_COLORS)[0]
        if not selected:
            index = hashlib.sha256(title.encode()).digest()[0] % len(PALETTE)
            selected = calendar_color or PALETTE[index]
        label = title
        if timed and start.date() == left:
            hours = start.strftime("%H:%M")
            label = f"{hours}  {title}"
        events.append((left, right, label, selected))
    return sorted(events, key=lambda item: (item[0], -(item[1] - item[0]).days, item[2:]))


def font_path():
    candidates = [
        os.getenv("CALENDAR_FONT"),
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "meiryo.ttc"),
        str(Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "YuGothM.ttc"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise AppError("日本語フォントを CALENDAR_FONT に指定してください。")


def render(first, events):
    cell = 164
    margin = 36
    weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(first.year, first.month)
    rows = []
    for week in weeks:
        lanes = []
        segments = []
        for start, end, label, fill in events:
            left, right = max(start, week[0]), min(end, week[-1])
            if left > right:
                continue
            start_col, end_col = (left - week[0]).days, (right - week[0]).days
            lane = next((i for i, last in enumerate(lanes) if last < start_col), len(lanes))
            if lane == len(lanes):
                lanes.append(end_col)
            else:
                lanes[lane] = end_col
            segments.append((start_col, end_col, lane, label, fill))
        rows.append((week, segments, 51 + 31 * max(3, len(lanes))))

    width = 2 * margin + 7 * cell
    height = 140 + sum(row[2] for row in rows) + margin
    if height > 12000:
        raise AppError("同じ週に予定が集中し、画像の高さが上限を超えました。")
    image = Image.new("RGB", (width, height), "#08090c")
    draw = ImageDraw.Draw(image)
    font = font_path()
    heading, small, day_font, bar_font = [ImageFont.truetype(font, size) for size in (48, 21, 24, 17)]
    draw.text((margin, 27), f"{first.year}年{first.month}月", font=heading, fill="#fafaff")
    weekday_colors = ("#ff9faa", "#c9cbd5", "#c9cbd5", "#c9cbd5", "#c9cbd5", "#c9cbd5", "#a9c6ff")
    for col, (label, fill) in enumerate(zip("日月火水木金土", weekday_colors)):
        draw.text((margin + cell * col + cell // 2, 113), label, font=small, fill=fill, anchor="mm")

    y = 140
    for week, segments, row_height in rows:
        for col, day in enumerate(week):
            x = margin + cell * col
            draw.rectangle((x, y, x + cell, y + row_height), fill="#101116", outline="#2a2d37")
            if day.month == first.month:
                draw.text((x + 12, y + 7), str(day.day), font=day_font, fill=weekday_colors[col])
        for left, right, lane, label, fill in segments:
            x1, x2 = margin + cell * left + 5, margin + cell * (right + 1) - 5
            top = y + 40 + lane * 31
            draw.rounded_rectangle((x1, top, x2, top + 25), radius=5, fill=fill, outline="#a8aab5")
            channels = [c / 255 for c in ImageColor.getrgb(fill)]
            linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
            luminance = sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
            text_fill = "#000000" if luminance > 0.179 else "#ffffff"
            available = x2 - x1 - 14
            if draw.textlength(label, font=bar_font) > available:
                while label and draw.textlength(label + "…", font=bar_font) > available:
                    label = label[:-1]
                label += "…"
            draw.text((x1 + 7, top + 12), label, font=bar_font, fill=text_fill, anchor="lm")
        y += row_height
    stream = io.BytesIO()
    image.save(stream, format="PNG", optimize=True)
    return stream.getvalue()


class Discord:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers["Authorization"] = "Bot " + setting("DISCORD_BOT_TOKEN")
        self.channel = setting("DISCORD_CHANNEL_ID")
        if not self.channel.isascii() or not self.channel.isdecimal():
            raise AppError("DiscordのチャンネルIDは半角数字で指定してください。")
        self.path = f"/channels/{self.channel}/messages"
        self.user = self.request("GET", "/users/@me")["id"]

    def request(self, method, path, **kwargs):
        for attempt in range(3):
            try:
                response = self.session.request(
                    method, "https://discord.com/api/v10" + path,
                    timeout=(10, 30), allow_redirects=False, **kwargs,
                )
            except requests.RequestException:
                raise AppError("Discordに接続できませんでした。") from None
            if response.ok and response.status_code < 300:
                return response.json()
            try:
                body = response.json()
            except ValueError:
                body = {}
            if response.status_code == 429 and attempt < 2:
                time.sleep(min(float(body.get("retry_after", 1)), 30))
                continue
            code = body.get("code")
            raise DiscordError(response.status_code, code if isinstance(code, int) else "不明")

    def owns_calendar(self, message):
        return message["author"]["id"] == self.user and message["content"].startswith(MARKER + "\n")

    def find_message(self):
        params = {"limit": 100}
        while True:
            messages = self.request("GET", self.path, params=params)
            message = next((item for item in messages if self.owns_calendar(item)), None)
            if message:
                return message
            if len(messages) < params["limit"]:
                return None
            params["before"] = messages[-1]["id"]

    def publish(self, months):
        message = self.find_message()
        content = MARKER + "\n" + "・".join(f"{first.year}年{first.month}月" for first, _ in months)
        names = []
        for first, events in months:
            data = [(start.isoformat(), end.isoformat(), title, color) for start, end, title, color in events]
            digest = hashlib.sha256(json.dumps([1, data], ensure_ascii=False).encode()).hexdigest()[:16]
            names.append(f"{first:%Y-%m}-{digest}.png")
        if message and message["content"] == content:
            previous_names = sorted(a["filename"] for a in message["attachments"])
            if previous_names == sorted(names):
                print(f"変更なし (投稿ID {message['id']})", flush=True)
                return
        previous_id = message["id"] if message else ""
        # A retry of the same update shares a nonce, but A → B → A makes three posts.
        nonce_input = ":".join((self.channel, previous_id, *names))
        nonce = hashlib.sha256(nonce_input.encode()).hexdigest()[:24]
        payload = {
            "content": content,
            "allowed_mentions": {"parse": []},
            "nonce": nonce,
            "enforce_nonce": True,
            "attachments": [],
        }
        files = {}
        for i, ((first, events), name) in enumerate(zip(months, names)):
            payload["attachments"].append({
                "id": i, "filename": name, "description": f"{first.year}年{first.month}月のカレンダー",
            })
            files[f"files[{i}]"] = (name, render(first, events), "image/png")
        result = self.request(
            "POST", self.path, data={"payload_json": json.dumps(payload)}, files=files,
        )
        print(f"カレンダーを新しく投稿しました (投稿ID {result['id']})", flush=True)


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ("demo", "preview", "inspect-colors", "once", "watch"):
        modes.add_argument("--" + mode, action="store_true")
    args = parser.parse_args()
    if args.inspect_colors:
        inspect(feed())
        return
    discord = None
    while True:
        started = time.monotonic()
        try:
            today = date(2026, 11, 1) if args.demo else datetime.now(JST).date()
            first = today.replace(day=1)
            source = Calendar.from_ical(DEMO) if args.demo else feed()
            months = [(month, month_events(source, month, next_month(month)))
                      for month in (first, next_month(first))]
            if args.preview or args.demo:
                folder = Path("preview")
                folder.mkdir(exist_ok=True)
                for month, events in months:
                    (folder / f"{month:%Y-%m}.png").write_bytes(render(month, events))
                print("preview フォルダーに2枚のPNGを保存しました。")
            else:
                if discord is None:
                    discord = Discord()
                discord.publish(months)
        except Exception as exc:
            if not args.watch:
                raise
            detail = str(exc) if isinstance(exc, AppError) else type(exc).__name__
            print(f"更新失敗。次の周期で再試行します ({detail})", file=sys.stderr, flush=True)
        if not args.watch:
            break
        time.sleep(max(0, 300 - (time.monotonic() - started)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        detail = str(exc) if isinstance(exc, AppError) else type(exc).__name__
        print(f"エラー ({detail})", file=sys.stderr)
        sys.exit(1)


