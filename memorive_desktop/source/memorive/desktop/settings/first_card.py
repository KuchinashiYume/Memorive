"""Connect an existing Codex login to the unassigned card writer on first use (an Agent's --setup-card-cli,
research/workspace/agent_entry.py). The settings page's mode stays as the user left it: it only says what the page
shows. announce() tells the user in the message centre what was set.
"""
from memorive.desktop.settings.contracts import DEFAULT_PROFILE_BY_NODE, risk_ids


MODEL = 'gpt-5.6-luna'


def card_node(settings):
    return next(n for n in settings['workflow']['nodes'] if n['node_id'] == 'card_distill')


def has_writer(settings):
    return card_node(settings)['profile_ref'] != DEFAULT_PROFILE_BY_NODE['card_distill']


def setup(controller):
    state = controller.revert()
    settings = state['settings']
    if has_writer(settings):
        return {'status': 'already_configured', 'profile_ref': card_node(settings)['profile_ref']}

    services = settings['cli_services']
    codex = next(s for s in services if s['config_id'] == 'codex-cli')
    model = next((m for m in codex['models'] if m['model_name'] == MODEL), None)
    registering = model is None or not codex['enabled']
    if registering:
        if model is None:
            from uuid import uuid4
            model = dict(profile_ref='cli:codex-cli:' + uuid4().hex, display_name=MODEL,
                         model_name=MODEL, thinking_mode='high', connection_status='UNVERIFIED')
            codex['models'].append(model)
        codex['enabled'] = True
        controller.save(settings, expected_revision=state['revision'], confirmed_risk_ids=risk_ids(settings))
    ref = model['profile_ref']
    if registering or model['connection_status'] != 'AVAILABLE':
        checked = controller.verify_cli_model(config_id='codex-cli', profile_ref=ref)
        if checked['status'] != 'AVAILABLE':
            return {'status': 'unavailable', 'model': MODEL, 'reason': checked['reason']}

    # Verification can take a turn of the CLI. Apply just the binding to the latest settings.
    state = controller.revert()
    settings = state['settings']
    node = card_node(settings)
    if has_writer(settings):
        return {'status': 'already_configured', 'profile_ref': node['profile_ref']}
    codex = next(s for s in settings['cli_services'] if s['config_id'] == 'codex-cli')
    if not codex['enabled'] or not any(m['profile_ref'] == ref and m['model_name'] == MODEL and
                                       m['connection_status'] == 'AVAILABLE' for m in codex['models']):
        raise ValueError('CLI_VERIFICATION_TARGET_CHANGED')
    node['profile_ref'] = ref
    review = next(n for n in settings['workflow']['nodes'] if n['node_id'] == 'transport_review')
    # The one-model start delivers a pending card. A reviewer the user mapped still runs.
    turned_off = review['enabled'] and review['profile_ref'] == DEFAULT_PROFILE_BY_NODE['transport_review']
    if turned_off:
        review['enabled'] = False
    controller.save(settings, expected_revision=state['revision'], confirmed_risk_ids=risk_ids(settings))
    return {'status': 'configured', 'profile_ref': ref, 'model': MODEL,
            'card_cross_check': review['enabled'], 'card_cross_check_turned_off': turned_off}


def announce(state_root, configured):
    """The message for the user after setup answered 'configured': which model writes the cards now, and that the
    cross-check was turned off when it was. state_root is the program's state folder, the profile's parent."""
    from uuid import uuid4
    from memorive.desktop.messages.projection import ProjectionIntegrityError, post
    from memorive.desktop.messages.store import MessageStore, utc_now
    from memorive.platform.language.messages import content
    identity = 'card-writer-' + uuid4().hex
    event = {'event_id': identity, 'event_type': 'USER_INFORMATION', 'job_id': identity, 'run_id': identity,
             'root_cause': 'CARD_WRITER_SET', 'occurred_at': utc_now(), 'severity': 'BLUE',
             'message_content': content('card_writer.set', model=configured['model'],
                                        check_off=configured['card_cross_check_turned_off'])}
    store = MessageStore(state_root / 'messages' / 'message_projection')
    # The open window writes its own messages to the same file: one it wrote in between takes the number.
    for _ in range(5):
        try:
            if post(store, event)['accepted_event_count']:
                return
        except ProjectionIntegrityError:
            pass
    raise ValueError('MESSAGE_NOT_POSTED')
