"""Connect an existing Codex login to the unassigned card writer on first use."""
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
        mode = 'ADVANCED' if settings['mode'] == 'NORMAL' else settings['mode']
        saved = controller.save_cli_services(services, mode=mode, expected_revision=state['revision'])
        if saved['status'] == 'BLOCKED':
            raise ValueError(saved['error_code'])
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
    if review['profile_ref'] == DEFAULT_PROFILE_BY_NODE['transport_review']:
        review['enabled'] = False
    controller.save(settings, expected_revision=state['revision'], confirmed_risk_ids=risk_ids(settings))
    return {'status': 'configured', 'profile_ref': ref, 'model': MODEL,
            'card_cross_check': review['enabled']}
