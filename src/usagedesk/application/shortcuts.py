"""Register new shortcuts before releasing any previous binding."""

from ..messages import tr


def change_bindings(backend, bindings, wanted, clean, persist):
    normalized = clean["keys"]
    added = {}
    try:
        for combo in wanted:
            if combo in bindings:
                continue
            occupied = {v[0] for v in (*bindings.values(), *added.values())}
            identifier = next(i for i in range(0x6000, 0xBFFF) if i not in occupied)
            if not backend.register(identifier, combo):
                raise ValueError(tr('단축키 {p0}을 등록할 수 없습니다. 다른 조합을 선택하세요.',
                                    p0=normalized[wanted[combo]]))
            added[combo] = (identifier, wanted[combo])
        if persist:
            persist(clean)
    except (OSError, ValueError):
        for identifier, _ in added.values():
            backend.unregister(identifier)
        raise
    for combo, (identifier, _) in bindings.items():
        if combo not in wanted:
            backend.unregister(identifier)
    all_bindings = bindings | added
    return {c: (all_bindings[c][0], a) for c, a in wanted.items()}
