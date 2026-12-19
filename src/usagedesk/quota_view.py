from dataclasses import dataclass, replace

from .formatting import (
    PROVIDER_NAMES,
    display_percent,
    limit_shape,
    percentage_text,
    reset_countdown,
)
from .i18n import tr

SERVICES = {'claude': 'Claude', 'codex': 'Codex', 'antigravity': 'Gemini', 'grokbot': 'Grok'}


def brief(pair, quota, options):
    number = value(pair, quota, options)
    if number is None:
        return '—'
    if 0 < number < 1:
        return '<1%'
    if 99 < number < 100:
        return '>99%'
    return f'{number:.0f}%'


@dataclass(frozen=True)
class QuotaPair:
    key: str
    provider: str
    label: str
    five: object = None
    week: object = None
    extras: tuple = ()
    snapshot: object = None
    status: str = ''


def pair_quotas(provider, snapshot, limits, status=''):
    """Pair only the same account/pool; keep model limits and credits as extras."""
    pools = {}
    for quota in limits:
        pool = snapshot.quota_groups.get(quota.key, 'account') if provider == 'antigravity' else 'account'
        row = pools.setdefault(pool, {'five': None, 'week': None, 'extras': []})
        slot = ('five' if quota.window_seconds == 18000 else
                'week' if quota.window_seconds == 604800
                and limit_shape(quota, provider) not in ('rounded_square', 'chamfered_square') else None)
        if slot and row[slot] is None:
            row[slot] = quota
        else:
            row['extras'].append(quota)
    if not pools:
        pools['account'] = {'five': None, 'week': None, 'extras': []}
    result = []
    for pool, row in pools.items():
        label = PROVIDER_NAMES[provider]
        if provider == 'antigravity' and pool != 'account':
            quota = row['five'] or row['week'] or row['extras'][0]
            label += ' · ' + quota.label.rsplit(' · ', 1)[0]
        result.append(QuotaPair(f'{provider}:{pool}', provider, label, row['five'], row['week'],
                                tuple(row['extras']), snapshot, status))
    return result


def service_pairs(snapshots, errors, statuses):
    """Independent of classic bar filtering. Never substitute CLI data for Cursor."""
    result = {}
    for provider, label in SERVICES.items():
        snapshot = snapshots.get(provider)
        status = statuses.get(provider, '')
        if provider == 'grokbot' and (snapshot is None or errors.get(provider) in {
                'AUTH_REQUIRED', 'LOCAL_AUTH_MISSING', 'INVALID_SESSION', 'STORAGE_ERROR'}):
            snapshot = None
            status = tr('사용량에서 Cursor를 다시 연결하세요.')
        limits = snapshot.limits if snapshot else []
        if provider == 'antigravity':
            limits = [q for q in limits if q.label.split(' · ')[0].casefold() == 'gemini']
        pair = pair_quotas(provider, snapshot, limits, status)[0]
        if provider == 'grokbot':
            pair = replace(pair, five=None, extras=())
        result[provider] = replace(pair, key='service:' + provider, label=label)
    return result


def value(pair, quota, options):
    return None if quota is None else display_percent(quota, options, provider=pair.provider, snapshot=pair.snapshot)


def percent(pair, quota, options):
    return '—' if quota is None else percentage_text(quota, options, pair.provider, pair.snapshot)


def pair_tooltip(pair, options):
    mode = tr('잔량') if options.quota_display == 'remaining' else tr('사용량')
    lines = [pair.label, mode]
    for period, quota in (('5h', pair.five), ('7d', pair.week)):
        if quota is None:
            lines.append(f'{period} · ' + tr('한도 미제공'))
        else:
            lines.append(f'{period} · {percent(pair, quota, options)} · {reset_countdown(quota)}')
    for quota in pair.extras:
        lines.append(f'{quota.label} · {percentage_text(quota, options, pair.provider, pair.snapshot)}')
    if pair.status:
        lines.append(pair.status)
    return '\n'.join(lines)


def reading_key(snapshot):
    """Freeze mutable collections so even an in-place edit invalidates the view."""
    if snapshot is None:
        return None
    return (
        snapshot.fetched_at, tuple(snapshot.limits), tuple(snapshot.notes),
        tuple(snapshot.warnings), tuple(snapshot.aliases.items()), snapshot.extra_usage_enabled,
        tuple(snapshot.quota_groups.items()), snapshot.extra_usage, snapshot.codex_credits,
    )


def snapshot_key(snapshots):
    return tuple((key, reading_key(snapshot)) for key, snapshot in snapshots.items())


def filtered_services(services, options, mode):
    result = {}
    for key, pair in services.items():
        mask = options.mask(mode, key)
        if mask is not None:
            pair = replace(pair, five=pair.five if mask & 1 else None,
                           week=pair.week if mask & 2 else None)
        result[key] = pair
    return result


def display_pairs(snapshots, options, select, statuses, authenticated, mode='capsule'):
    """Apply the same provider order and visibility rules in the preview and live ribbons."""
    pairs = []
    for provider in SERVICES:
        snapshot = snapshots.get(provider)
        if snapshot is None and provider not in authenticated:
            continue
        mask = options.mask(mode, provider)
        if mask == 0:
            continue
        if mask is None and options.hide_unselected and options.mode == 'custom' and not any(
                key.startswith(provider + '/') for key in options.selected):
            continue
        limits = (select(snapshot, provider, options, mode) if mask is not None
                  else select(snapshot, provider, options))
        if mode == 'tray' and provider == 'antigravity':
            limits = [q for q in limits if q.label.split(' · ')[0].casefold() == 'gemini']
        rows = pair_quotas(provider, snapshot, limits, statuses.get(provider, ''))
        if mode == 'tray':
            rows = [replace(rows[0], label=SERVICES[provider])]
        if provider == 'grokbot':
            rows = [replace(rows[0], label='Grok', five=None, extras=())]
        pairs.extend(rows)
    return pairs
