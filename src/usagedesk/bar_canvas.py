"""Shared rendering and layout for the classic bar and its preview."""

from __future__ import annotations

import time

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
)

from .display_options import visible_limits
from .formatting import (
    PROVIDER_NAMES,
    SPRING_DURATION,
    fill_range,
    interpolate_fill,
    percentage_text,
    quota_caption,
    resolve_gauge_shape,
    resolve_limit_color_hex,
    spring_progress,
    weekly_explanation,
)
from .i18n import tr
from .quota_paint import label_color
from .quota_rules import effective_usage
from .shapes import paint_quota_gauge


def empty_provider_text(pane, provider):
    if provider in pane.tasks:
        return tr("조회 중…")
    if pane.errors.get(provider) in ('AUTH_REQUIRED', 'CLAUDE_REPORT_MISSING'):
        return tr('재연결')
    snapshot = pane.snapshots.get(provider)
    if snapshot:
        if snapshot.limits:
            return tr("기본 한도 표시") if any(q.used_percent is not None for q in snapshot.limits) else tr("사용률 미제공")
        return tr("사용률 미제공") if provider == 'codex' else tr("한도 확인")
    if pane.errors.get(provider) == "USAGE_UNAVAILABLE":
        return tr("사용률 미제공")
    if pane.sessions[provider].tokens is not None and pane.errors.get(provider) != "AUTH_REQUIRED":
        return tr("다시 시도") if pane.errors.get(provider) else tr("조회 대기")
    return tr('연결')


def program_label(name, metrics):
    """Balance the complete name on at most two lines without eliding it."""
    if metrics.horizontalAdvance(name) <= 80 or len(name) < 2:
        return name
    candidates = []
    for index in range(1, len(name)):
        first, second = name[:index].rstrip(), name[index:].lstrip()
        if not first or not second:
            continue
        width = max(metrics.horizontalAdvance(first), metrics.horizontalAdvance(second))
        natural = (name[index - 1] in " _-:/" or name[index] in " _-:/"
                   or name[index - 1].islower() and name[index].isupper())
        candidates.append((width + (0 if natural else 10), first + "\n" + second))
    return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else name


def cpu_text(owner, key):
    value = getattr(owner, "cpu_values", {}).get(key)
    return f"CPU {value.percent:.1f}%" if value and value.percent is not None else "CPU —"


def cpu_tooltip(owner, key):
    value = getattr(owner, "cpu_values", {}).get(key)
    states = {
        "not_running": tr("실행 중인 로컬 AI 프로세스를 찾지 못했습니다."),
        "untracked": tr("프로세스를 특정할 수 없습니다. HTML·문서와 공유 브라우저는 파일별 CPU를 구분할 수 없습니다."),
        "sampling": tr("CPU 측정 중입니다. 다음 갱신을 기다려 주세요."),
        "unavailable": tr("프로세스 종료 또는 접근 제한으로 CPU를 측정할 수 없습니다."),
        "ready": tr("이 PC의 프로세스와 관측된 하위 프로세스 합계 · 전체 CPU 용량 기준 0–100% · 약 2초 간격"),
    }
    return "\n" + cpu_text(owner, key) + " · " + states.get(value.state if value else "sampling", states["unavailable"])


class BarCanvas(QWidget):
    """Shared bar metrics and drawing, with no shell registration or settings writes."""
    _spinner_angle = 0.0
    _transition_start = None

    def available_geometry(self):
        return self.screen().availableGeometry()

    def reposition(self):
        pass

    def colors(self):
        dark = self.options.appearance == "dark" or (
            self.options.appearance == "system"
            and QApplication.palette().window().color().lightness() < 128
        )
        foreground = QColor("#f3f5f8" if dark else "#202633")
        background = QColor("#20242c" if dark else "#fafbfe")
        if self.options.theme == "translucent":
            background.setAlpha(232)
        return foreground, background, QColor("#444c5b" if dark else "#dce1e9")

    def rebuild(self, stale):
        height, font_size = {"compact": (34, 9), "standard": (42, 10), "prominent": (50, 12)}[
            self.options.size
        ]
        self.setFont(QFont("Segoe UI", font_size))
        metrics = QFontMetrics(self.font())
        caption_font = QFont(self.font())
        caption_font.setPointSizeF(max(7, font_size - 2))
        caption_metrics = QFontMetrics(caption_font if self.options.percentages else self.font())
        available = self.available_geometry()
        maximum = max(200, available.width() - (0 if self.options.placement in ("top", "bottom") else 24))
        self.program_entries = [e for e in getattr(self.owner, "entries", ())
                                if e.id in self.options.programs]
        book = getattr(self.pane, 'profiles', None)
        providers = [(key, name) for key, name in PROVIDER_NAMES.items()
                     if key in self.pane.cards and
                     (key not in {'antigravity', 'grok'} or key in self.pane.snapshots
                      or self.pane.sessions[key].tokens is not None
                      or book and any(not a.original for a in book.active(key,'classic')))]
        providers = [(key, name) for key, name in providers
                     if self.options.mask('classic', key) != 0]
        if self.options.hide_unselected and self.options.mode == "custom":
            providers = [(key, name) for key, name in providers
                         if self.options.mask('classic', key) or any(s.startswith(key + "/") for s in self.options.selected)]
        if book:
            providers = [(a.uid,k,book.title(a,name),self.pane.snapshots.get(k) if a.original else book.snapshot(a))
                         for k,name in providers for a in book.active(k,'classic')
                         if not a.original or k not in {'grok','antigravity'} or k in self.pane.snapshots
                         or self.pane.sessions[k].tokens is not None]
        else:
            providers = [(k,k,name,self.pane.snapshots.get(k)) for k,name in providers]
        self.by_quota = {id(q):snap for _,_,_,snap in providers if snap for q in snap.limits}
        self.extra_rects = []
        budgets, demands, title_widths = {}, {}, {}
        for uid, provider, name, snapshot in providers:
            if self.options.provider_names:
                title_width = max(metrics.horizontalAdvance(name),
                                  caption_metrics.horizontalAdvance("CPU 100.0%") if self.options.cpu_ai else 0) + 42
            elif self.options.cpu_ai:
                title_width = max(35, QFontMetrics(caption_font).horizontalAdvance('CPU 100.0%') + 12)
            else:
                title_width = 35
            title_widths[uid] = title_width
            quotas = visible_limits(snapshot, provider, self.options)
            if quotas:
                content = sum(max(metrics.horizontalAdvance(
                    percentage_text(q, self.options, provider, snapshot)),
                    caption_metrics.horizontalAdvance(quota_caption(q, self.options, provider=provider, snapshot=snapshot)))
                    + (25 if self.options.icons else 0) + 16 for q in quotas)
            else:
                text = empty_provider_text(self.pane, provider) if uid == provider else book.errors.get(uid, '—')
                content = metrics.horizontalAdvance(text) + 18
            demands[uid] = title_width + max(44, content)
            budgets[uid] = title_width + 44
        # Two-line full names, then tighter spacing, one font step, and spare bar space.
        normal_budget = min(360, maximum // 3)
        self.cpu_program_width = caption_metrics.horizontalAdvance("CPU 100.0%") + 12 if self.options.cpu_programs else 0
        self.program_padding = 6
        self.program_font = QFont(self.font())
        self.program_font.setPointSize(max(8, font_size - 1))

        def program_rows():
            program_metrics = QFontMetrics(self.program_font)
            rows = []
            for entry in self.program_entries:
                text = program_label(entry.name, program_metrics)
                width = max(program_metrics.horizontalAdvance(line) for line in text.split("\n"))
                rows.append((width + self.program_padding * 2 + self.cpu_program_width, "program", text, entry.id,
                             tr('{p0}\n{p1}\n클릭하여 열기', p0=entry.name, p1=entry.script_path)
                             + (cpu_tooltip(self.owner, entry.id) if self.options.cpu_programs else "")))
            return rows

        rows = program_rows()
        if sum(row[0] for row in rows) > normal_budget:
            self.program_padding = 4
            rows = program_rows()
        if sum(row[0] for row in rows) > normal_budget:
            self.program_font.setPointSize(max(8, font_size - 2))
            rows = program_rows()
        # Height must accommodate both lines at the current DPI, without shrinking gauges.
        if rows:
            height = max(height, QFontMetrics(self.program_font).lineSpacing() * 2 + 4)
        available_content = max(0, maximum - 28 - 96 - 8 * len(providers))
        spare = max(0, available_content - sum(demands.values()) - 12)
        program_budget = min(max(normal_budget, spare),
                             max(44, available_content - sum(budgets.values()) - 12))
        program_items, self.hidden_programs = [], []
        program_width = 0
        for index, row in enumerate(rows):
            reserve = 44 if index < len(rows) - 1 else 0
            if program_width + row[0] + reserve > program_budget:
                self.hidden_programs = self.program_entries[index:]
                program_items.append((44, "programs", f"+{len(self.hidden_programs)}", "",
                                      tr('바에 선택한 나머지 프로그램 · 전체 이름으로 표시')))
                program_width += 44
                break
            program_items.append(row)
            program_width += row[0]
        if program_items:
            program_width += 12
        total_budget = max(0, available_content - program_width)
        if sum(budgets.values()) > total_budget:
            budgets = dict.fromkeys(budgets, total_budget // len(providers))
        else:
            remaining_budget = total_budget - sum(budgets.values())
            while remaining_budget:
                needy = [key for key in budgets if budgets[key] < demands[key]]
                if not needy:
                    break
                share = max(1, remaining_budget // len(needy))
                for key in needy:
                    added = min(share, demands[key] - budgets[key], remaining_budget)
                    budgets[key] += added
                    remaining_budget -= added
        items = []
        x = 28
        for uid, provider, name, snapshot in providers:
            budget = budgets[uid]
            start_x = x
            title = name if self.options.provider_names else ''
            width = min(title_widths[uid], max(35, budget - 44))
            status = name + '\n' + (self.pane.cards[provider][0].text() if uid == provider else book.errors.get(uid, ''))
            if self.options.cpu_ai:
                status += cpu_tooltip(self.owner, provider)
            items.append((QRect(x, 0, width, height), "provider", title, None, provider, status))
            x += width
            remaining = budget - width
            quotas = visible_limits(snapshot, provider, self.options)
            if not quotas:
                text = empty_provider_text(self.pane, provider) if uid == provider else book.errors.get(uid, '—')
                width = min(max(40, remaining), metrics.horizontalAdvance(text) + 18)
                items.append((QRect(x, 0, width, height), "detail", text, None, provider, status))
                x += width
            for index, quota in enumerate(quotas):
                text = percentage_text(quota, self.options, provider, snapshot)
                caption = quota_caption(quota, self.options, provider=provider, snapshot=snapshot)
                width = max(metrics.horizontalAdvance(text), caption_metrics.horizontalAdvance(caption))
                width += (25 if self.options.icons else 0) + 16
                reserve = 44 if index < len(quotas) - 1 else 0
                if width + reserve > remaining:
                    count = len(quotas) - index
                    items.append((QRect(x, 0, 44, height), "detail", f"+{count}", None,
                                  provider, tr('상세 창에서 전체 한도 보기')))
                    x += 44
                    break
                tooltip = (tr('{p0} · {p1}\n사용률 미제공 · 인증 연결됨', p0=name, p1=quota.label)
                           if quota.used_percent is None else
                           tr('{p0} · {p1}\n사용 {p2:g}%', p0=name, p1=quota.label, p2=quota.used_percent))
                if quota.reset_at_utc:
                    tooltip += tr('\n초기화 {p0:%m-%d %H:%M}', p0=quota.reset_at_utc.astimezone())
                tooltip += weekly_explanation(quota, provider, snapshot)
                tooltip += f"\n{status}"
                items.append((QRect(x, 0, width, height), "detail", text, quota, provider, tooltip))
                x += width
                remaining -= width
            if uid != provider:
                self.extra_rects.append(QRect(start_x,0,x-start_x,height))
            x += 8
        content_width = x + program_width + 96
        target_width = content_width
        if self.options.length == "wide":
            target_width = max(content_width, min(800, maximum))
        if self.options.length == "full" or self.options.placement in ("top", "bottom"):
            target_width = maximum
        x = max(x, target_width - program_width - 96)
        self.program_separator = x if program_items else None
        if program_items:
            x += 12
        for width, action, text, entry_id, tooltip in program_items:
            items.append((QRect(x, 0, width, height), action, text, None, entry_id, tooltip))
            x += width
        for action, text, tooltip in (
            ("refresh", "↻", tr('사용량 새로고침')),
            ("settings", "⚙", tr('표시 설정')),
            ("menu", "⋯", tr('프로그램 · 위치 초기화 · 종료')),
        ):
            items.append((QRect(x, 0, 30, height), action, text, None, "", tooltip))
            x += 30
        self.items = items
        self.setFixedSize(x + 6, height)
        self.setAccessibleName(tr('UsageDesk 사용량 바. ') + "; ".join(item[5] for item in items))
        self.reposition()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        foreground, background, border = self.colors()
        painter.setPen(QPen(border, 1))
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 11, 11)
        painter.setPen(border)
        for column in (11, 16):
            for row in (-5, 0, 5):
                painter.drawPoint(column, self.height() // 2 + row)
        if self.program_separator is not None:
            painter.drawLine(self.program_separator + 5, 10, self.program_separator + 5,
                             self.height() - 10)
        for rect, action, text, quota, provider, _tooltip in self.items:
            painter.setPen(foreground)
            if action == "provider":
                pixmap = self.service_images[provider]
                if not self.options.provider_names:
                    size = min(23, rect.height() - 16) if self.options.cpu_ai else 23
                    top = 2 if self.options.cpu_ai else (rect.height() - size) / 2
                    target = QRectF(rect.left() + (rect.width() - size) / 2, top, size, size)
                    painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
                    if self.options.cpu_ai:
                        painter.save()
                        font = QFont(self.font())
                        font.setPointSizeF(max(7, font.pointSizeF() - 2))
                        painter.setFont(font)
                        painter.drawText(rect.adjusted(2, size + 2, -2, -1),
                                         Qt.AlignHCenter | Qt.AlignBottom, cpu_text(self.owner, provider))
                        painter.restore()
                    continue
                target = QRectF(rect.left() + 5, (rect.height() - 23) / 2, 23, 23)
                painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
                caption = painter.fontMetrics().elidedText(text, Qt.ElideRight, rect.width() - 28)
                painter.setPen(label_color(provider, self.options, light=background.lightness() >= 128))
                painter.drawText(rect.adjusted(28, 0, 0, -12 if self.options.cpu_ai else 0), Qt.AlignCenter, caption)
                if self.options.cpu_ai:
                    painter.setPen(foreground)
                    painter.save()
                    font = QFont(self.font())
                    font.setPointSizeF(max(7, font.pointSizeF() - 2))
                    painter.setFont(font)
                    painter.drawText(rect.adjusted(28, 17, 0, 0), Qt.AlignCenter, cpu_text(self.owner, provider))
                    painter.restore()
                continue
            if action in ("program", "programs"):
                painter.save()
                painter.setFont(self.program_font)
                padding = self.program_padding if action == "program" else 4
                cpu_width = self.cpu_program_width if action == "program" else 0
                painter.drawText(rect.adjusted(padding, 0, -padding-cpu_width, 0), Qt.AlignCenter, text)
                if cpu_width:
                    font = QFont(self.font())
                    font.setPointSizeF(max(7, font.pointSizeF() - 2))
                    painter.setFont(font)
                    painter.drawText(QRect(rect.right()-cpu_width, 0, cpu_width, rect.height()),
                                     Qt.AlignCenter, cpu_text(self.owner, provider))
                painter.restore()
                continue
            if action != "detail":
                # Draw controls as vectors: no missing glyphs on Windows/offscreen fonts.
                center = rect.center()
                x, y = center.x(), center.y()
                painter.setPen(QPen(foreground, 1.5, Qt.SolidLine, Qt.RoundCap))
                painter.setBrush(Qt.NoBrush)
                if action == "refresh":
                    painter.save()
                    painter.translate(x, y)
                    if self.pane.is_visually_refreshing():
                        painter.rotate(self._spinner_angle)
                    painter.drawArc(QRectF(-6, -6, 12, 12), 45 * 16, 290 * 16)
                    painter.drawLine(5, -6, 5, -1)
                    painter.drawLine(5, -1, 0, -1)
                    painter.restore()
                elif action == "settings":
                    for offset, knob in ((-5, -2), (0, 3), (5, -3)):
                        painter.drawLine(x - 7, y + offset, x + 7, y + offset)
                        painter.setBrush(background)
                        painter.drawEllipse(QRectF(x + knob - 2, y + offset - 2, 4, 4))
                else:
                    painter.setBrush(foreground)
                    for offset in (-5, 0, 5):
                        painter.drawEllipse(QRectF(x + offset - 1, y - 1, 2, 2))
                    if getattr(self.owner, "has_unacknowledged_update", lambda: False)():
                        painter.setPen(Qt.NoPen)
                        painter.setBrush(QColor("#ef4444"))
                        painter.drawEllipse(QRectF(x + 6, y - 9, 6, 6))
                continue
            if quota is None:
                painter.drawText(rect, Qt.AlignCenter, text)
                continue
            snapshot = self.by_quota.get(id(quota))
            model_index = sum(
                1
                for prev in (snapshot.limits if snapshot else ())
                if prev is not quota
                and prev.key.startswith(("weekly_scoped:", "seven_day_"))
                and prev.key != "seven_day"
                and (snapshot.limits.index(prev) < snapshot.limits.index(quota) if quota in snapshot.limits else False)
            )
            shape = resolve_gauge_shape(
                quota, provider, model_index, ring_style=self.options.ring_style
            )
            color_mode = "mono" if self.options.theme == "mono" else self.options.ring_color_mode
            color = QColor(
                resolve_limit_color_hex(
                    quota,
                    provider,
                    snapshot,
                    model_index=model_index,
                    color_mode=color_mode,
                    custom_colors={
                        "5h": self.options.color_5h,
                        "7d": self.options.color_7d,
                        "model": self.options.color_model,
                        "extra": self.options.color_extra,
                    },
                    mono_hex=foreground.name(),
                )
            )
            left = rect.left() + 5
            used_val = effective_usage(quota, provider, snapshot).used
            if self.options.icons:
                gauge_rect = QRectF(left, (rect.height() - 19) / 2, 19, 19)
                if quota.badge_text is not None:
                    paint_quota_gauge(
                        painter,
                        gauge_rect,
                        shape,
                        border,
                        color,
                        None,
                        None,
                        badge_text=quota.badge_text,
                        text_color=foreground,
                    )
                else:
                    start_f = end_f = None
                    if used_val is not None:
                        if self._transition_start is not None:
                            elapsed = time.monotonic() - self._transition_start
                            prog = spring_progress(elapsed)
                            s_range = fill_range(used_val, self._transition_from_remaining)
                            e_range = fill_range(used_val, self._transition_to_remaining)
                            cur = interpolate_fill(s_range, e_range, prog)
                            start_f, end_f = cur.start, cur.end
                        else:
                            cur = fill_range(used_val, self.options.quota_display == "remaining")
                            start_f, end_f = cur.start, cur.end
                    paint_quota_gauge(painter, gauge_rect, shape, border, color, start_f, end_f)
                left += 25
            painter.setPen(foreground)
            text_rect = QRect(left, rect.top(), rect.right() - left, rect.height())
            if self.options.percentages:
                shown_text = text
                if self._transition_start is not None and quota.badge_text is None:
                    if used_val is not None:
                        t_clamped = min(
                            1.0, max(0.0, (time.monotonic() - self._transition_start) / SPRING_DURATION)
                        )
                        from_v = (100.0 - min(100.0, used_val)) if self._transition_from_remaining else min(100.0, used_val)
                        to_v = (100.0 - min(100.0, used_val)) if self._transition_to_remaining else min(100.0, used_val)
                        interp_v = round(from_v + (to_v - from_v) * t_clamped)
                        shown_text = f"{interp_v}%"
                painter.drawText(text_rect.adjusted(0, 0, 0, -12), Qt.AlignVCenter | Qt.AlignLeft, shown_text)
                font = painter.font()
                small = QFont(font)
                small.setPointSizeF(max(7, font.pointSizeF() - 2))
                painter.setFont(small)
                painter.setPen(color)
                painter.drawText(text_rect.adjusted(0, 17, 0, 0), Qt.AlignVCenter | Qt.AlignLeft,
                                 quota_caption(quota, self.options, provider=provider, snapshot=snapshot))
                painter.setFont(font)
            else:
                painter.drawText(text_rect, Qt.AlignCenter, quota_caption(quota, self.options, provider=provider, snapshot=snapshot))
