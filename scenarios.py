"""页面和报告共用试验类型。已有组无需迁移。"""

KINDS = ('auto', 'sequence', 'time', 'step')


def scenario_kind(group):
    nodes = group['nodes']
    if len(nodes) <= 1:
        return 'single'
    kind = group.get('kind', 'auto')
    if kind in KINDS[1:]:
        return kind
    if any(n.get('level') not in ('', None) for n in nodes):
        return 'step'
    if len(nodes) == 2:
        return 'pair'
    if any((n.get('plan') or 0) > 0 for n in nodes) or sum(n.get('hours') is not None for n in nodes) >= 2:
        return 'time'
    return 'sequence'
